"""Read-only WooCommerce product gallery proof for exact public target; no credentials."""
import json, sys, time
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from verify import public_url, checked_media, compare_pixels, require, wait_loaded

ROOT=Path("product-evidence")
KEYS={"phase","pages","position","count","old_full","new_full","old_main","new_main","old_nav","new_nav","caption","alt"}

def job_read():
    j=json.loads(Path(sys.argv[1]).read_text())
    require(set(j)==KEYS and j["phase"] in ("before","after"),"Unexpected job")
    require(type(j["pages"]) is list and len(j["pages"])==2 and len(set(j["pages"]))==2,"Expected two exact public pages")
    for p in j["pages"]: public_url(p);require(urlparse(p).path.startswith("/lakas/"),"Not apartment")
    for key in ("old_full","new_full","old_main","new_main","old_nav","new_nav"): public_url(j[key],media=True)
    require(j["count"]==22 and j["position"]==21,"Wrong gallery scope")
    for k in ("full","main","nav"):
        require(j["new_"+k].endswith(".webp") and j["old_"+k].rsplit(".",1)[0]==j["new_"+k].rsplit(".",1)[0],"Not exact conversion")
    return j

def view(browser,j,pageurl,number,width,height):
    phase=j["phase"];kind="old" if phase=="before" else "new";full=j[kind+"_full"];main=j[kind+"_main"];nav=j[kind+"_nav"]
    prefix=f"p{number}-{phase}-{width}"
    context=browser.new_context(viewport={"width":width,"height":height},device_scale_factor=1,service_workers="block")
    page=context.new_page()
    try:
        r=page.goto(pageurl,wait_until="domcontentloaded",timeout=60000)
        require(r and r.status==200 and page.url==pageurl,"Unexpected page")
        reject=page.get_by_role("button",name="Mind elutasítása",exact=True)
        try:
            reject.wait_for(state="visible",timeout=5000);reject.click(timeout=10000)
        except Exception:
            if reject.is_visible(): raise
        g=page.locator(".woocommerce-product-gallery")
        require(g.count()==1,"Gallery not unique")
        g.scroll_into_view_if_needed(timeout=30000)
        slides=g.locator(".woocommerce-product-gallery__wrapper > .woocommerce-product-gallery__image:not(.clone)")
        slides.nth(j["position"]-1).wait_for(state="attached",timeout=30000)
        require(slides.count()==j["count"],"Gallery size mismatch")
        ordered=slides.locator("a").evaluate_all("aa=>aa.map(a=>a.getAttribute('href'))")
        require(len(ordered)==j["count"] and ordered.count(full)==1 and ordered[j["position"]-1]==full,"Exact full position mismatch")
        slide=slides.nth(j["position"]-1);img=slide.locator("img").first
        require(img.get_attribute("src")==main and slide.get_attribute("data-thumb")==nav,"Main/nav markup mismatch")
        require(img.get_attribute("alt")==j["alt"] and img.get_attribute("data-caption")==j["caption"],"Caption/ALT mismatch")
        thumbs=g.locator(".flex-control-thumbs li img")
        thumbs.nth(j["position"]-1).wait_for(state="visible",timeout=45000)
        require(thumbs.count()==j["count"],"Thumbnail count mismatch")
        thumb=thumbs.nth(j["position"]-1)
        require(thumb.get_attribute("src")==nav,"Navigation thumbnail mismatch")
        thumb.click(timeout=15000)
        page.wait_for_function("(e)=>e.classList.contains('flex-active-slide')",arg=slide.element_handle(),timeout=15000)
        img.scroll_into_view_if_needed(timeout=15000)
        page.mouse.move(1,1);page.wait_for_timeout(800)
        im=wait_loaded(img)
        allowed=img.evaluate("""e=>[e.getAttribute('src'),...(e.getAttribute('srcset')||'').split(',').map(s=>s.trim().split(/\\s+/)[0])]""")
        require(im["src"] in allowed and im["src"].rsplit(".",1)[-1]==main.rsplit(".",1)[-1],"Displayed source differs from exact stage")
        require(slide.evaluate("e=>e.classList.contains('flex-active-slide')"),"Target not active")
        img.screenshot(path=str(ROOT/f"{prefix}-gallery.png"),timeout=15000)
        page.screenshot(path=str(ROOT/f"{prefix}-gallery-viewport.png"),timeout=15000)
        trigger=g.locator(".woocommerce-product-gallery__trigger")
        require(trigger.count()==1,"Lightbox trigger not unique")
        trigger.click(timeout=15000)
        lightbox=page.locator(".pswp--open")
        lightbox.wait_for(state="visible",timeout=20000)
        actual=lightbox.locator(f'img.pswp__img[src="{full}"]:visible')
        actual.first.wait_for(state="visible",timeout=20000)
        require(actual.count()==1,"Full image not unique")
        decoded=wait_loaded(actual.first)
        require(decoded["src"]==full and [decoded["w"],decoded["h"]]==[2560,1129],"Lightbox actual image mismatch")
        actual.first.screenshot(path=str(ROOT/f"{prefix}-lightbox.png"),timeout=20000)
        page.screenshot(path=str(ROOT/f"{prefix}-lightbox-viewport.png"),timeout=15000)
        return {"page":pageurl,"width":width,"height":height,"ordered":ordered,"caption":j["caption"],"alt":j["alt"],"main":im,"full":decoded,"nav":nav,"passed":True}
    except Exception:
        try:
            page.screenshot(path=str(ROOT/f"{prefix}-failure.png"),timeout=5000)
            g=page.locator(".woocommerce-product-gallery")
            if g.count()==1:
                diag=g.evaluate("""g=>({slides:[...g.querySelectorAll('.woocommerce-product-gallery__image')].map(e=>({cls:e.className,href:e.querySelector('a')?.href})),thumbs:[...g.querySelectorAll('.flex-control-thumbs img')].map(e=>({src:e.src,cls:e.className})),pswp:!!document.querySelector('.pswp--open')})""")
                (ROOT/f"{prefix}-diagnostic.json").write_text(json.dumps(diag,indent=2))
        except Exception: pass
        raise
    finally:
        context.close()

def main():
    ROOT.mkdir(exist_ok=True)
    out={"passed":False,"views":[]}
    try:
        j=job_read();out["job"]=j
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True);ctx=b.new_context();media=ctx.new_page()
            blobs={};out["media"]={}
            for k in ("old_full","new_full","old_main","new_main","old_nav","new_nav"):
                blobs[k],out["media"][k]=checked_media(media,j[k])
            out["pixel_comparison"]={k:compare_pixels(blobs["old_"+k],blobs["new_"+k]) for k in ("full","main","nav")}
            ctx.close()
            for n,u in enumerate(j["pages"],1):
                for w,h in ((1366,936),(320,740)):out["views"].append(view(b,j,u,n,w,h))
            b.close()
        out["passed"]=True
    except Exception as e:
        out["error"]=str(e)[:2000]
    finally:
        (ROOT/"receipt.json").write_text(json.dumps(out,ensure_ascii=False,indent=2))
        print(json.dumps(out,ensure_ascii=False,indent=2))
    return 0 if out["passed"] else 1

if __name__=="__main__":sys.exit(main())
