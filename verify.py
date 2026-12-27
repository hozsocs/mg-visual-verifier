"""Read-only public-page verification. No WordPress credentials or writes."""
import hashlib
import io
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse
from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import sync_playwright

HOST = "mestergeneral.hu"
ARTIFACT = Path("evidence")

def require(condition, message):
    if not condition:
        raise AssertionError(message)

def public_url(value, *, media=False):
    u = urlparse(value)
    require(u.scheme == "https" and u.hostname == HOST and not u.username
            and not u.password and not u.port and not u.query and not u.fragment,
            "URL outside exact public origin")
    if media:
        require(u.path.startswith("/wp-content/uploads/") and
                bool(re.search(r"\.(png|jpe?g|webp)$", u.path, re.I)),
                "Not a public raster media URL")
    else:
        require(not u.path.startswith(("/wp-admin", "/wp-json", "/wp-login")),
                "Admin routes are prohibited")
    return value

def validate_job(job):
    require(set(job) == {"page","widget","position","count","phase","old_full","new_full","old_thumb","new_thumb"},
            "Unexpected or missing job key")
    public_url(job["page"])
    for k in ("old_full","new_full","old_thumb","new_thumb"):
        public_url(job[k], media=True)
    require(re.fullmatch(r"[a-z0-9]{7,16}", job["widget"]), "Invalid widget")
    require(type(job["position"]) is int and type(job["count"]) is int and
            1 <= job["position"] <= job["count"] <= 250, "Invalid slide scope")
    require(job["phase"] in ("before","after"), "Invalid phase")
    for k in ("new_full","new_thumb"):
        require(job[k].endswith(".webp"), "New target must be WebP")
    require(job["old_full"] != job["new_full"] and job["old_thumb"] != job["new_thumb"], "Identical URL")
    return job

def compare_pixels(old, new):
    with Image.open(io.BytesIO(old)) as a, Image.open(io.BytesIO(new)) as b:
        require(a.size == b.size, "Original and WebP dimensions differ")
        require(a.getexif().get(274,1) == b.getexif().get(274,1), "Orientation changed")
        a, b = a.convert("RGBA"), b.convert("RGBA")
        d = ImageChops.difference(a,b)
        stat = ImageStat.Stat(d)
        alpha_max = d.getchannel("A").getextrema()[1]
        mae = sum(stat.mean[:3]) / 3
        rmse = (sum(x*x for x in stat.rms[:3]) / 3)**0.5
        require(alpha_max == 0, "Alpha channel changed")
        require(mae <= 2.5 and rmse <= 7.5, f"Pixel difference exceeds gate: {mae:.3f}/{rmse:.3f}")
        return {"dimensions":list(a.size),"mae":round(mae,4),"rmse":round(rmse,4),"alpha_max":alpha_max}

def checked_media_once(page, url):
    public_url(url, media=True)
    response = page.goto(url, wait_until="load", timeout=45000)
    require(response and response.status == 200 and response.url == url and page.url == url, f"Media HTTP or redirect failure: {url}")
    body = response.body()
    mime = response.headers.get("content-type","").split(";")[0].lower()
    require(len(body) <= 64 * 1024 * 1024, "Media exceeds 64 MiB verifier limit")
    if url.endswith(".webp"):
        require(mime == "image/webp", "WebP MIME mismatch")
    require(mime in ("image/png","image/jpeg","image/webp"),f"Media MIME is {mime}; bytes={len(body)}")
    with Image.open(io.BytesIO(body)) as img:
        require(img.format in ("PNG","JPEG","WEBP"), "Unexpected raster format")
        if url.endswith(".webp"):
            require(img.format == "WEBP", "WebP file contents mismatch")
        dimensions = list(img.size)
        img.verify()
    return body, {"url":url,"status":response.status,"mime":mime,"sha256":hashlib.sha256(body).hexdigest(),
                  "size":len(body),"dimensions":dimensions}

def checked_media(page, url):
    # A transient 200 HTML response or interrupted download is not a pass.
    # Retry only the public read; the last failed attempt remains a hard gate.
    for attempt in range(3):
        try:
            return checked_media_once(page,url)
        except Exception as e:
            print(f"MEDIA_ATTEMPT {attempt+1}/3 {url}: {type(e).__name__}: {e}")
            if attempt==2:
                raise
            time.sleep(3*(attempt+1))

def slide_is_clickable(slide):
    return slide.evaluate("""e=>{
      const r=e.getBoundingClientRect(), w=e.closest('.swiper') || e.parentElement.parentElement;
      const b=w.getBoundingClientRect();
      return e.getAttribute('aria-hidden')!=='true' && !e.hasAttribute('inert')
        && r.width>0 && r.height>0 && Math.min(r.right,b.right)-Math.max(r.left,b.left) > r.width*.80;
    }""")

def rendered_caption(slide):
    return slide.evaluate("""e=>{
      const c=e.querySelector('figcaption,.elementor-image-carousel-caption,.swiper-slide-caption');
      if(!c) return '';
      const r=c.getBoundingClientRect(), swiper=e.closest('.swiper') || e.parentElement.parentElement;
      const b=swiper.getBoundingClientRect(), cs=getComputedStyle(c);
      if(cs.display==='none'||cs.visibility!=='visible'||Number(cs.opacity)<.5
         ||r.width<=0||r.height<=0|| Math.min(r.right,b.right)-Math.max(r.left,b.left)<r.width*.8)
          return '';
      return (c.innerText||'').trim();
    }""")

def select_slide(page, widget, slide, job):
    widget.scroll_into_view_if_needed(timeout=30000)
    widget.hover(timeout=10000)
    # This site's three-up desktop carousel styles the center slide rather
    # than Swiper's active (left-most) slide. Use rendered caption as evidence.
    page.wait_for_timeout(800)
    for _ in range(job["count"]+8):
        if slide_is_clickable(slide) and rendered_caption(slide):
            return
        centers=widget.locator(".swiper-slide[aria-label]").evaluate_all("""ss=>ss.flatMap(e=>{
          const c=e.querySelector('figcaption,.elementor-image-carousel-caption,.swiper-slide-caption');
          if(!c) return [];
          const r=c.getBoundingClientRect(), sw=e.closest('.swiper')||e.parentElement.parentElement;
          const b=sw.getBoundingClientRect(), cs=getComputedStyle(c);
          if(cs.display==='none'||cs.visibility!=='visible'||Number(cs.opacity)<.5
             ||r.width<=0||r.height<=0|| Math.min(r.right,b.right)-Math.max(r.left,b.left)<r.width*.8
             ||!(c.innerText||'').trim()) return [];
          return [e.getAttribute('aria-label')];
        })""")
        if len(centers)!=1:
            page.wait_for_timeout(500)
            continue
        m=re.fullmatch(r"(\d+)\s*/\s*(\d+)",centers[0])
        require(m and int(m.group(2))==job["count"],"Rendered caption slide index missing")
        number=int(m.group(1))
        if number == job["position"]:
            page.wait_for_timeout(500)
            continue
        name="Előző dia" if number>job["position"] else "Következő dia"
        control=widget.get_by_role("button",name=name,exact=True)
        require(control.count()==1,f"Unique carousel button not found: {name}")
        control.click(timeout=10000)
        page.wait_for_timeout(850)
    raise AssertionError("Target image and caption never became visibly centered")

def dom_media(locator):
    return locator.evaluate("""e=>({src:e.currentSrc,w:e.naturalWidth,h:e.naturalHeight,
       complete:e.complete,visible:e.getBoundingClientRect().width>0})""")

def wait_loaded(locator, timeout=30):
    end = time.monotonic()+timeout
    while time.monotonic()<end:
        info = dom_media(locator)
        if info["complete"] and info["w"]>0 and info["h"]>0 and info["visible"]:
            return info
        time.sleep(.2)
    raise AssertionError("Image failed to decode visibly")

def check_view(browser, job, size, receipts):
    width,height=size
    context = browser.new_context(viewport={"width":width,"height":height},device_scale_factor=1,
                                  service_workers="block")
    page = context.new_page()
    prefix=f"{job['phase']}-{width}"
    try:
        # Page is public and the verifier never signs in or submits anything.
        resp=page.goto(job["page"],wait_until="domcontentloaded",timeout=60000)
        require(resp and resp.status==200, "Page HTTP failed")
        require(urlparse(page.url).hostname==HOST,"Unexpected navigation")
        widget=page.locator(f'[data-id="{job["widget"]}"]')
        require(widget.count()==1,"Widget not uniquely found")
        widget.scroll_into_view_if_needed(timeout=30000)
        # Reject optional cookies in this isolated browser context only.
        reject=page.get_by_role("button",name="Mind elutasítása",exact=True)
        try:
            reject.wait_for(state="visible",timeout=6000)
            reject.click(timeout=10000)
        except Exception:
            if reject.is_visible(): raise
        label=f'{job["position"]} / {job["count"]}'
        stage="old" if job["phase"]=="before" else "new"
        full,thumb=job[stage+"_full"],job[stage+"_thumb"]
        # Elementor initializes Swiper asynchronously, particularly below the fold.
        # The exact aria label and link must both match; a missing optional Swiper
        # index is accepted only with a complete, independently ordered slide list.
        try:
            widget.locator(".swiper-slide-active[aria-label]").first.wait_for(state="attached",timeout=45000)
            slide=widget.locator(f'.swiper-slide[aria-label="{label}"]').filter(
                has=page.locator(f'a[data-elementor-open-lightbox="yes"][href="{full}"]'))
            slide.first.wait_for(state="attached",timeout=20000)
            require(slide.count()==1,"Exact carousel slide not uniquely found")
            index=slide.get_attribute("data-swiper-slide-index")
            if index is not None:
                require(index==str(job["position"]-1),"Swiper index mismatch")
            else:
                ordered=widget.locator(".swiper-slide:not(.swiper-slide-duplicate)")
                require(ordered.count()==job["count"],"Carousel slide count mismatch")
                require(ordered.nth(job["position"]-1).get_attribute("aria-label")==label,
                        "Carousel ordinal mismatch")
        except Exception as e:
            details=widget.evaluate("""e=>({slides:[...e.querySelectorAll('.swiper-slide')].map(s=>({
                label:s.getAttribute('aria-label'),index:s.getAttribute('data-swiper-slide-index'),
                active:s.classList.contains('swiper-slide-active'),
                target:!!s.querySelector('a[data-elementor-open-lightbox="yes"]')
            })), initialized:!!e.querySelector('.swiper-initialized')})""")
            print("CAROUSEL_DIAGNOSTIC",json.dumps(details))
            raise e
        link=slide.locator("a[data-elementor-open-lightbox='yes']")
        require(link.count()==1,"Lightbox link missing")
        require(link.get_attribute("href")==full,"Unexpected lightbox link")
        select_slide(page,widget,slide,job)
        img=slide.locator("img.swiper-slide-image")
        require(img.count()==1,"Thumbnail missing")
        thumb_dom=wait_loaded(img)
        require(thumb_dom["src"]==thumb,"Unexpected displayed thumbnail")
        require([thumb_dom["w"],thumb_dom["h"]]==receipts[stage+"_thumb"]["dimensions"],"Thumbnail dimensions mismatch")
        caption=rendered_caption(slide)
        if not caption:
            print("CAPTION_DIAGNOSTIC",slide.evaluate("""e=>({slide:e.outerHTML.slice(0,6000),
                visibleCaptions:[...e.closest('[data-id]').querySelectorAll('[class*="caption"],figcaption')]
                .filter(x=>x.getBoundingClientRect().width>0).map(x=>({cls:x.className,text:x.innerText})).slice(0,70)})"""))
        require(bool(caption.strip()),"Caption missing")
        slide.screenshot(path=str(ARTIFACT/f"{prefix}-gallery.png"),timeout=15000)
        require(slide_is_clickable(slide),"Slide moved before lightbox click")
        link.click(timeout=15000)
        lightbox=page.locator(".elementor-lightbox:visible")
        lightbox.wait_for(state="visible",timeout=20000)
        actual=lightbox.locator(f'img[src="{full}"]:visible')
        actual.first.wait_for(state="visible",timeout=20000)
        full_dom=wait_loaded(actual.first)
        require(full_dom["src"]==full,"Unexpected lightbox image")
        require([full_dom["w"],full_dom["h"]]==receipts[stage+"_full"]["dimensions"],"Lightbox dimensions mismatch")
        actual.first.screenshot(path=str(ARTIFACT/f"{prefix}-lightbox.png"),timeout=20000)
        page.screenshot(path=str(ARTIFACT/f"{prefix}-viewport.png"),timeout=15000)
        return {"width":width,"height":height,"page":page.url,"caption":caption,
                "thumb":thumb_dom,"full":full_dom,"status":"passed"}
    except Exception:
        try: page.screenshot(path=str(ARTIFACT/f"{prefix}-failure.png"),timeout=5000)
        except Exception: pass
        raise
    finally:
        context.close()

def main():
    ARTIFACT.mkdir(exist_ok=True)
    result={"passed":False,"views":[]}
    try:
        job=validate_job(json.loads(Path(sys.argv[1] if len(sys.argv)>1 else "job.json").read_text()))
        result["job"]=job
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            ctx=browser.new_context()
            media={}
            blobs={}
            result["media"]=media
            media_page=ctx.new_page()
            for key in ("old_full","old_thumb","new_full","new_thumb"):
                blobs[key],media[key]=checked_media(media_page,job[key])
            result["pixel_comparison"]={k:compare_pixels(blobs["old_"+k],blobs["new_"+k])
                                        for k in ("full","thumb")}
            ctx.close()
            for size in [(1366,936),(320,740)]:
                result["views"].append(check_view(browser,job,size,media))
            browser.close()
        require(result["views"][0]["caption"]==result["views"][1]["caption"],"Viewport captions differ")
        result["passed"]=True
    except Exception as e:
        result["error"]=str(e)[:1000]
    finally:
        (ARTIFACT/"receipt.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
        print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result["passed"] else 1

if __name__=="__main__":
    sys.exit(main())
