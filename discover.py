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
import pair_evidence

PAGE = "https://mestergeneral.hu/bnaresidence/galeria/"
WIDGET = "a31f2c09"
COUNT = 54
OUTPUT = Path("auto-evidence")
MAX_JOBS = 3
WATCH_FILE = Path("watch.json")


def load_watch():
    if not WATCH_FILE.exists(): return []
    watches=json.loads(WATCH_FILE.read_text())
    verify.require(isinstance(watches,list) and len(watches)<=2,"Watch list limit exceeded")
    used=set()
    for w in watches:
        verify.require(set(w)<= {"family_id","job","before_run"} and {"family_id","job"}<=set(w),"Invalid watch entry")
        verify.require(type(w["family_id"]) is int and w["family_id"]>0,"Invalid family ID")
        j=verify.validate_job(w["job"])
        verify.require(j["page"]==PAGE and j["widget"]==WIDGET and j["count"]==COUNT and j["phase"]=="before","Watch scope mismatch")
        verify.require(j["position"] not in used,"Duplicate watch position")
        used.add(j["position"])
        if "before_run" in w: verify.require(type(w["before_run"]) is int and w["before_run"]>0,"Invalid before run")
    return watches


def watch_phase(rows,j):
    matches=set(); fulls=set()
    for r in rows:
        m=re.fullmatch(r"(\d+)\s*/\s*(\d+)",r["label"] or "")
        if not m or (int(m.group(1)),int(m.group(2)))!=(j["position"],j["count"]): continue
        if r["full"]: fulls.add(r["full"])
        for stage,phase in (("old","before"),("new","after")):
            if r["full"]==j[stage+"_full"] and j[stage+"_thumb"] in (r.get("thumbs") or []): matches.add(phase)
    verify.require(len(matches)==1 and len(fulls)==1,"Exact watch slide not uniquely identified")
    return next(iter(matches))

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

def diagnostic(page, response, attempt, failed):
    data={"http_status":response.status if response else None,"failed":failed}
    try:
        # Capture only the expected public gallery, never a private or redirected page.
        data["final_url"]=page.url.split("?")[0].split("#")[0]
        if page.url == PAGE:
            data["title"]=page.title()[:200]
            data["widget_count"]=page.locator(f'[data-id="{WIDGET}"]').count()
            data["wrappers"]=page.locator(".mg-project-gallery-carousel").evaluate_all("""els=>els.map(e=>({id:e.getAttribute('data-id'),group:e.getAttribute('data-group'),lightbox_groups:[...new Set([...e.querySelectorAll('[data-elementor-lightbox-slideshow]')].map(a=>a.getAttribute('data-elementor-lightbox-slideshow')))],labels:[...new Set([...e.querySelectorAll('.swiper-slide[aria-label]')].map(s=>s.getAttribute('aria-label')))]}))""")
            if failed:
                page.screenshot(path=str(OUTPUT/f"attempt-{attempt}-failure.png"),timeout=10000)
    except Exception as e:
        data["diagnostic_error"]=str(e)[:300]
    (OUTPUT/f"attempt-{attempt}-dom.json").write_text(json.dumps(data,ensure_ascii=False,indent=2))

def discover(watches, attempt):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width":1366,"height":936}, service_workers="block")
        page = ctx.new_page()
        r=None
        try:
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
        except Exception:
            diagnostic(page,r,attempt,True)
            raise
        diagnostic(page,r,attempt,False)
        jobs={}
        for row in rows:
            j=candidate(row)
            if j:
                pos=j["position"]
                if pos in jobs and jobs[pos]!=j: raise AssertionError("Conflicting public slide identity")
                jobs[pos]=j
        labels=set()
        for row in rows:
            m=re.fullmatch(r"(\d+)\s*/\s*(\d+)",row["label"] or "")
            verify.require(m and int(m.group(2))==COUNT,"Unexpected carousel label")
            labels.add(int(m.group(1)))
        verify.require(labels==set(range(1,COUNT+1)),"Incomplete public carousel")
        watch_states=[]
        for w in watches:
            j=w['job']; phase=watch_phase(rows,j)
            ready=bool(available(ctx,j['new_full']) and available(ctx,j['new_thumb']))
            verify.require(phase!='after' or ready,'Live WebP watch target not available')
            watch_states.append({'family_id':w['family_id'],'position':j['position'],'phase':phase,'state':'ready_to_verify' if ready else 'waiting_publish','job':dict(j,phase=phase)})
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
        return [j for _,j in published],len(rows),list(jobs.values()),watch_states

def main():
    OUTPUT.mkdir(exist_ok=True)
    report={"scope":"public BNA gallery only","passed":False,"jobs":[]}
    ret=1
    try:
        import time
        watches=load_watch()
        for attempt in range(2):
            try:
                jobs,rows,candidates,watch_states=discover(watches, attempt+1)
                break
            except Exception as e:
                report.setdefault("read_attempt_errors",[]).append(str(e)[:400])
                if attempt==1: raise
                time.sleep(4)
        report.update(slides_observed=rows,png_candidates=len(candidates),candidate_jobs=candidates,published_candidates=len(jobs),watch=watch_states)
        # Prioritize the exact native family. Never infer after success from absence of a PNG.
        selected=[s["job"] for s in watch_states if s["state"]=="ready_to_verify"]
        # While an exact family is watched, do not let an unrelated candidate
        # cause its otherwise successful verification to fail or repeat old tests.
        jobs=selected if watches else jobs
        # Run the known job on the initial push if no pending published PNG exists.
        # The scheduled run never repeatedly tests a completed case just for a pass.
        if not watches and not jobs and os.environ.get("DISCOVERY_SMOKE")=="1":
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
            entry={"position":j["position"],"phase":j["phase"],"job":j,
                   "passed":rc==0 and receipt.get("passed") is True,
                   "receipt":str(dest/"receipt.json")}
            w=next((x for x in watches if x["job"]["position"]==j["position"]),None)
            if w:
                entry["family_id"]=w["family_id"]
            if w and j["phase"]=="after" and entry["passed"]:
                try:
                    entry["paired_evidence"]=pair_evidence.pair_after(dest,w)
                except Exception as e:
                    entry["paired_evidence"]={"passed":False,"error":str(e)[:1000]}
                    entry["passed"]=False
            report["jobs"].append(entry)
        report["passed"]=all(x["passed"] for x in report["jobs"])
        report["result"]=("verified_candidates" if report["passed"] else "verification_failed") if report["jobs"] else ("waiting_for_watched_publication" if watches else "no_published_candidate")
        ret=0 if report["passed"] else 1
    except Exception as e:
        report["result"]="failed";report["error"]=str(e)[:1000]
    finally:
        (OUTPUT/"discovery.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
        print(json.dumps(report,ensure_ascii=False,indent=2))
    return ret
if __name__=="__main__":
    sys.exit(main())
