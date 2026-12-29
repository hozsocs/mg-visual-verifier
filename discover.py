"""Read-only, bounded discovery of published WebP candidates in the public BNA gallery.

No WP credentials, no writes to the site, no private data. A discovered job is
only a candidate. The existing native exact plan and approval gates remain
authoritative. Successful screenshots/receipts are GitHub artifacts.
"""
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
import verify

PAGE = "https://mestergeneral.hu/bnaresidence/galeria/"
WIDGET = "a31f2c09"
COUNT = 54
OUTPUT = Path("auto-evidence")
MAX_JOBS = 3

def candidate(row):
    m = re.fullmatch(r"(\d+)\s*/\s*(\d+)", row["label"] or "")
    if not m or int(m.group(2)) != COUNT: return None
    pos = int(m.group(1))
    full = row["full"]
    if not full: return None
    try: verify.public_url(full, media=True)
    except Exception: return None
    prefix = "https://mestergeneral.hu/wp-content/uploads/2026/12/"
    if not full.startswith(prefix+"BNA-"): return None
    match = re.fullmatch(r"(.+?)(?:-scaled)?\.png", full)
    if not match: return None
    thumbs = set(t for t in (row.get("thumbs") or [row.get("thumb")]) if isinstance(t,str)
                 and re.fullmatch(re.escape(match.group(1))+r"-1024x\d+\.png", t))
    if len(thumbs)!=1: return None
    thumb=next(iter(thumbs))
    try: verify.public_url(thumb, media=True)
    except Exception: return None
    job = dict(page=PAGE, widget=WIDGET, position=pos, count=COUNT, phase="before",
               old_full=full,new_full=full[:-4]+".webp",old_thumb=thumb,new_thumb=thumb[:-4]+".webp")
    try: return verify.validate_job(job)
    except Exception: return None

def available(ctx, url):
    try:
        r = ctx.request.head(url, timeout=8000, max_redirects=0,
                             headers={"Accept":"image/webp"})
        try:
            if r.status != 200 or r.url != url or r.headers.get("content-type","").split(";")[0].lower() != "image/webp":
                return None
            return r.headers.get("last-modified","") or "unknown"
        finally:
            r.dispose()
    except Exception: return None

def discover():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width":1366,"height":936}, service_workers="block")
        page = ctx.new_page()
        r = page.goto(PAGE, wait_until="domcontentloaded",timeout=60000)
        verify.require(r and r.status==200 and page.url==PAGE,"Public gallery unavailable")
        w=page.locator(f'[data-id="{WIDGET}"]')
        w.first.wait_for(state="attached",timeout=45000)
        verify.require(w.count()==1,f"Widget not unique: {w.count()}")
        w.scroll_into_view_if_needed(timeout=30000)
        w.locator(".swiper-slide-active[aria-label]").first.wait_for(state="attached",timeout=45000)
        rows=w.locator(".swiper-slide[aria-label]").evaluate_all("""ss=>ss.map(e=>{
          const a=e.querySelector('a[data-elementor-open-lightbox="yes"]');
          const im=e.querySelector('img.swiper-slide-image');
          const raw=im?[im.currentSrc,im.src,im.getAttribute('src'),
                   im.getAttribute('data-src'),im.getAttribute('data-lazy-src'),
                   ...[im.getAttribute('srcset'),im.getAttribute('data-srcset'),im.getAttribute('data-lazy-srcset')].flatMap(v=>(v||'').split(',').map(x=>x.trim().split(/\\s+/)[0]))]:[];
          const thumbs=raw.filter(Boolean).flatMap(x=>{try{return [new URL(x,document.baseURI).href]}catch{return []}});
          return {label:e.getAttribute('aria-label'),full:a?a.href:null,thumbs};
        })""")
        jobs={}
        for row in rows:
            j=candidate(row)
            if j:
                pos=j["position"]
                if pos in jobs and jobs[pos]!=j: raise AssertionError("Conflicting public slide identity")
                jobs[pos]=j
        verify.require(len(rows)>=COUNT,"Incomplete public carousel")
        published=[]
        for j in jobs.values():
            full=available(ctx,j["new_full"])
            if full and available(ctx,j["new_thumb"]):
                published.append((full,j))
        browser.close()
        # Prefer recent published targets; position serves only as tie-breaker.
        # Last-Modified parsing is for ordering only; verifier checks actual bytes.
        from email.utils import parsedate_to_datetime
        def stamp(item):
            try: return parsedate_to_datetime(item[0]).timestamp()
            except Exception: return 0
        published.sort(key=lambda i:(stamp(i),i[1]["position"]),reverse=True)
        return [j for _,j in published],len(rows),list(jobs.values())

def main():
    OUTPUT.mkdir(exist_ok=True)
    report={"scope":"public BNA gallery only","passed":False,"jobs":[]}
    ret=1
    try:
        import time
        for attempt in range(2):
            try:
                jobs,rows,candidates=discover()
                break
            except Exception as e:
                report.setdefault("read_attempt_errors",[]).append(str(e)[:400])
                if attempt==1: raise
                time.sleep(4)
        report.update(slides_observed=rows,png_candidates=len(candidates),candidate_jobs=candidates,published_candidates=len(jobs))
        # Run the known job on the initial push if no pending published PNG exists.
        # The scheduled run never repeatedly tests a completed case just for a pass.
        if not jobs and os.environ.get("DISCOVERY_SMOKE")=="1":
            jobs=[verify.validate_job(json.loads(Path("job.json").read_text()))]
            report["mode"]="smoke_explicit"
        else:
            report["mode"]="discovered"
        report["deferred_candidates"]=[j["position"] for j in jobs[MAX_JOBS:]]
        for j in jobs[:MAX_JOBS]:
            dest=OUTPUT/f"slide-{j['position']}-{j['phase']}"
            dest.mkdir(exist_ok=True)
            filename=dest/"job.json";filename.write_text(json.dumps(j,ensure_ascii=False,indent=2))
            verify.ARTIFACT=dest
            sys.argv=["verify.py",str(filename)]
            rc=verify.main()
            receipt=json.loads((dest/"receipt.json").read_text())
            report["jobs"].append({"position":j["position"],"phase":j["phase"],"job":j,
                                   "passed":rc==0 and receipt.get("passed") is True,
                                   "receipt":str(dest/"receipt.json")})
        report["passed"]=all(x["passed"] for x in report["jobs"])
        report["result"]="verified_candidates" if report["jobs"] else "no_published_candidate"
        ret=0 if report["passed"] else 1
    except Exception as e:
        report["result"]="failed";report["error"]=str(e)[:1000]
    finally:
        (OUTPUT/"discovery.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
        print(json.dumps(report,ensure_ascii=False,indent=2))
    return ret
if __name__=="__main__":
    sys.exit(main())
