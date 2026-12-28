#!/usr/bin/env python3
"""Exercise the download-to-reader path with an isolated home and synthetic documents."""
import argparse
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from check_browser import ROOT, Firefox, Chromium


def gesture(b,selector,start,stop=None):
    """Send a real pointer sequence in relative media coordinates."""
    def xy(pair):
        return b.script("""const r=document.querySelector(arguments[0]).getBoundingClientRect();
            return [Math.round(r.x+r.width*arguments[1]),Math.round(r.y+r.height*arguments[2])]""",selector,*pair)
    x,y=xy(start)
    if isinstance(b,Chromium) and b.script("return innerWidth<=760"):
        def fire(kind,points):
            b.devtools("Input.dispatchTouchEvent",type=kind,touchPoints=points)
        fire("touchStart",[{"x":x,"y":y,"id":0}])
        if stop:
            x,y=xy(stop)
            fire("touchMove",[{"x":x,"y":y,"id":0}])
        fire("touchEnd",[])
        return
    steps=[{"type":"pointerMove","duration":0,"origin":"viewport","x":x,"y":y},
           {"type":"pointerDown","button":0}]
    if stop:
        x,y=xy(stop)
        steps.append({"type":"pointerMove","duration":100,"origin":"viewport","x":x,"y":y})
    steps.append({"type":"pointerUp","button":0})
    pointer="touch" if b.script("return innerWidth<=760") else "mouse"
    b.request("/actions",{"actions":[{"type":"pointer","id":"review-"+pointer,"parameters":{"pointerType":pointer},"actions":steps}]})

def comment(b,text):
    b.script("g('commentText').value=arguments[0];g('commentText').dispatchEvent(new Event('input'))",text)

def figure_review(b):
    b.script("document.querySelector('.figures .assetCard').click()")
    b.wait("document.querySelector('.asset-comment') && g('assetBody').querySelector('canvas')")
    b.script("document.querySelector('.asset-comment').click()")
    b.wait("document.querySelector('.mark-frame canvas')?.clientWidth>120 && g('commentText')")
    gesture(b,".mark-frame",(.68,.78),(.47,.49))
    b.wait("document.querySelector('.remark-location').textContent.includes('x ')")
    b.script("""document.querySelector('[data-topic="labels"]').click();document.querySelector('.priority-option input').click()""")
    comment(b,"Label the low point in July and show the difference between the two stations.")
    b.wait("!g('saveComment').disabled && !g('saveAnother').disabled")
    b.shot("demo-annotation")
    # Observe the explicit user download in memory. Saving a comment must never call it.
    b.script("""window.markDownloads=[];
        const click=HTMLAnchorElement.prototype.click;
        HTMLAnchorElement.prototype.click=function(){
          if(!this.download.endsWith('.png'))return click.call(this);
          window.markDownloads.push(this.download);
          const img=new Image();
          img.onload=()=>window.markDimensions=[img.width,img.height];
          img.src=this.href;
        };g('exportMark').click()""")
    b.wait("window.markDimensions && window.markDownloads.length===1")
    assert b.script("""return !window.markDownloads[0].includes('/')&&markDimensions.every(n=>n>20&&n<=2400)&&
        markDimensions[0]<document.querySelector('.mark-frame canvas').width""")
    b.script("g('modalClose').click()")
    b.wait("!g('modal').open&&!g('commentText')")
    b.script("document.querySelector('.asset-comment').click()")
    b.wait("document.querySelector('.draft-notice')&&g('commentText').value.includes('July')&&document.querySelector('.mark-frame canvas')")
    assert b.script("return document.querySelector('.priority-option input').checked")
    for w,h in [(320,568),(390,844),(768,820),(980,700)]:
        b.size(w,h)
        assert b.script("""return [g('modal'),...document.querySelectorAll('.remark-body,.remark-form,.mark-tools,.note-controls')].
            every(n=>n.scrollWidth<=n.clientWidth+1)"""),w
    b.size(390,844)
    b.script("g('modal').scrollTop=0")
    gesture(b,".mark-frame",(.47,.49),(.68,.78))
    b.wait("document.querySelector('.remark-location').innerText.includes('x 47')")
    assert b.script("return g('saveComment').getBoundingClientRect().bottom<=innerHeight")
    b.shot("demo-figure-mobile")
    b.size(1440,920)
    b.script("g('saveAnother').click()")
    b.wait("g('modal').open&&g('commentText').value===''&&document.querySelector('.prior-mark')&&!document.querySelector('.remark-progress').hidden")
    gesture(b,".mark-frame",(.11,.28))
    comment(b,"Clarify the units.")
    b.script("g('saveComment').click()")
    b.wait("!g('modal').open&&document.querySelector('.asset-comments').textContent.includes('2')")
    b.script("document.querySelector('.asset-comments').click()")
    b.wait("document.querySelector('.reading-note-link')?.textContent.includes('units')")
    b.script("document.querySelector('.reading-note .square').click()")
    b.wait("g('commentText')?.value.includes('units')&&document.querySelector('.mark-frame .pin')")
    b.script("document.querySelector('.note-controls .bad').click()")
    assert b.script("return g('modal').open&&g('commentText').value.includes('units')")
    b.script("document.querySelector('.note-controls .bad').click()")
    b.wait("!g('modal').open&&document.querySelector('.asset-comments').textContent.includes('1')&&g('assetBody').querySelector('.region-recall')")
    b.script("document.querySelector('.asset-comments').click()")
    b.wait("document.querySelector('.reading-note-link')?.textContent.includes('July')")
    b.script("document.querySelector('.reading-note-link').click()")
    b.wait("!g('modal').open && g('assetPreview').open")
    b.script("g('assetClose').click()")
    b.wait("!g('assetPreview').open && !history.state?.asset")
    assert b.script("return window.markDownloads.length===1")

def paper_review(b):
    b.wait("g('quickNote').textContent.includes('1') && document.querySelector('.reading-note-link')?.textContent.includes('July')")
    b.script("document.querySelector('.reading-note-link').click()")
    b.wait("document.querySelector('.figure-stage .region-recall .region-marker')")
    assert b.script("return document.querySelector('.figure-note')?.textContent.includes('July')")
    b.script("document.querySelector('.figure-note').click();document.querySelector('.figure-notes .square').click()")
    b.wait("document.querySelector('.mark-frame canvas')&&g('commentText').value.includes('July')")
    b.script("g('modalClose').click();g('regionNote').click()")
    b.wait("g('book').classList.contains('marking') && !g('markNotice').hidden")
    b.script("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))")
    b.wait("!g('book').classList.contains('marking') && g('markNotice').hidden")
    b.script("g('regionNote').click()")
    gesture(b,'#book [data-page="1"]',(.12,.46),(.39,.60))
    b.wait("g('modal').open && document.querySelector('.mark-frame canvas') && !document.querySelector('.region-marker').hidden")
    comment(b,"Explain the sampling interval in the caption.")
    b.script("document.querySelector('.clear-mark').click()")
    b.wait("document.querySelector('.mark-frame .region-marker').hidden")
    b.size(390,844)
    b.script("g('modal').scrollTop=0")
    gesture(b,".mark-frame",(.22,.71))
    b.wait("document.querySelector('.mark-frame .region-marker.pin')")
    b.shot("demo-annotation-mobile")
    b.script("g('commentText').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',ctrlKey:true}))")
    b.wait("!g('modal').open && document.querySelectorAll('.reading-note').length===2")
    b.size(1440,920)
    b.script("g('quickNote').querySelector('em').click()")
    b.wait("!g('history').hidden && g('copyList').textContent.includes('2')")
    b.script("document.querySelector('.reading-note .reading-note-link').click()")
    b.wait("g('book').querySelector('.region-recall .pin')")
    b.script("document.querySelector('.reading-note .resolve-note').click()")
    b.wait("document.querySelector('.reading-note.resolved input:disabled') && g('copyList').textContent.includes('1')")
    b.script("document.querySelector('.note-filter').value='figures';document.querySelector('.note-filter').dispatchEvent(new Event('change'))")
    b.wait("document.querySelectorAll('.reading-note').length===1 && document.querySelector('.reading-note').innerText.includes('July')")
    b.script("Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:s=>{window.testCopy=s}}});g('copyList').click()")
    b.wait("window.testCopy?.includes('July') && window.testCopy.includes('chart-1.pdf')")
    result=b.script("return window.testCopy")
    assert all(k in result for k in ("origin at top left","High priority","Labels","figures/chart-1.pdf","x ","y ")),result
    assert "sampling interval" not in result and "data:image" not in result
    b.script("document.querySelector('.note-filter').value='all';document.querySelector('.note-filter').dispatchEvent(new Event('change'));document.querySelector('.resolved .resolve-note').click()")
    b.wait("g('copyList').textContent.includes('2')")
    b.script("g('language').click()")
    b.wait("document.querySelector('.reading-note').innerText.includes('sampling interval') && g('copyList').textContent.includes('复制')")
    b.script("g('theme').click();document.querySelector('.reading-note .square').click()")
    b.wait("document.querySelector('.mark-frame .pin')&&g('commentText').value.includes('sampling interval')&&document.documentElement.dataset.theme==='dark'")
    b.shot("demo-annotation-zh")
    b.script("g('modalClose').click();g('theme').click();g('language').click();g('toast').hidden=true")
    b.wait("document.documentElement.lang==='en' && !g('modal').open")
    b.shot("demo-feedback")
    b.script("g('toggle').click();g('page').value='1';g('page').dispatchEvent(new Event('blur'))")
    for w in (320,360,390,760,761,820,920,1024,1140,1280):
        b.size(w,820)
        clipped=b.script("""return [...document.querySelectorAll('#top,footer,.toolbar,#quickNote')].
            filter(n=>n.scrollWidth>n.clientWidth+2).map(n=>[n.id||n.className,n.scrollWidth,n.clientWidth])""")
        assert not clipped,(w,clipped)
        if w==390:
            b.script("g('regionNote').click()")
            b.wait("document.querySelector('#book .sheet:not(.loading)')")
            gesture(b,'#book [data-page="1"]',(.10,.45),(.54,.63))
            b.wait("g('modal').open && document.querySelector('.mark-frame canvas') && !g('exportMark').disabled")
            assert b.script("return !document.body.classList.contains('concentrate') && !document.querySelector('.mark-frame .pin')")
            b.script("g('modalClose').click()")
    b.size(1440,920)
    assert b.script("return performance.getEntriesByType('resource').every(e=>e.name.startsWith(location.origin+'/')||e.name.startsWith('blob:'))")
    print("Verified project-to-reader notes, drafts, pixel-free handoff, page pins, resolution and locale changes")


def run(browser, screens, script):
    with tempfile.TemporaryDirectory(prefix="texview-trial-") as path:
        base=Path(path)
        original=base/"personal"
        original.mkdir()
        (original/"library.json").write_text("no live library allowed")
        tmp=base/"sessions"
        tmp.mkdir()
        env={**os.environ,"HOME":str(base),"TMPDIR":str(tmp),"TEXVIEW_HOME":str(original)}
        cmd=[sys.executable,"-I","-B",script]
        health=json.loads(subprocess.check_output([*cmd,"doctor","--json"],env=env,cwd=base))
        assert health["ok"],health
        service=subprocess.Popen([*cmd,"demo","--json"],env=env,cwd=base,stdout=subprocess.PIPE)
        try:
            assert select.select([service.stdout],[],[],15)[0]
            data=json.loads(service.stdout.readline())
            assert data["bind"]=="127.0.0.1" and data["token"] and data["port"] and not data["build"]
            assert urlsplit(data["url"]).hostname=="127.0.0.1"
            with browser(base,screens).running() as b:
                b.size(1440,920)
                b.request("/url",{"url":data["url"].split("?")[0]+"?lang=en"})
                b.wait("g('token') && g('title').textContent.includes('workspace')")
                b.shot("demo-login")
                b.script("g('token').value='placeholder';window.alive=true;g('language').click()")
                b.wait("g('title').textContent.includes('打开') && g('token').value==='placeholder' && window.alive")
                b.script("g('language').click()")
                b.wait("g('title').textContent.includes('workspace') && g('token').type==='password'")
                b.request("/url",{"url":data["url"]+"&lang=en"})
                b.wait("document.querySelectorAll('#items .loaded').length===3 && !location.search")
                if b.script("return document.documentElement.dataset.theme==='dark'"):
                    b.script("g('appearance').click()")
                assert b.script("return g('headingText').textContent==='All projects'")
                b.shot("demo-library")
                b.script("window.anchorTest=true;g('filter').value='Urban';g('filter').dispatchEvent(new Event('input'));g('language').click()")
                b.wait("window.anchorTest && g('headingText').textContent==='搜索结果' && g('filter').value==='Urban'")
                b.script("g('language').click();g('filter').value='';g('filter').dispatchEvent(new Event('input'))")
                b.wait("window.anchorTest && g('headingText').textContent==='All projects' && document.documentElement.lang==='en'")
                b.script("g('addPaper').click()")
                b.wait("g('sheet').open && g('details').querySelector('textarea').value.startsWith('Use texview')")
                b.shot("demo-add")
                b.script("g('cancel').click()")
                for width in (320,390,768,960):
                    b.size(width,812)
                    assert b.script("return g('language').clientWidth>=36 && g('language').getBoundingClientRect().right<=innerWidth")
                    if width==390:
                        b.shot("demo-library-mobile")
                    assert b.script("return ['bar','heading','shelf','workspace'].every(id=>g(id).scrollWidth<=g(id).clientWidth+1)"),width
                b.size(1440,920)
                b.script("Array.from(document.querySelectorAll('.entry .paperName')).find(n=>n.textContent==='Urban rivers').click()")
                b.wait("document.querySelectorAll('.paperCard img').length===2 && document.querySelectorAll('.figures canvas').length===3")
                b.shot("demo-project")
                for width in (320,360,390,768,844):
                    b.size(width,844)
                    if width==320:
                        b.shot("demo-small")
                    clipped=b.script("""return [...document.querySelectorAll('#workspace,#bar,.paperCard,.projectIntro,.paperActions,.projectFilters,.categoryTabs')].filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.id||n.className)""")
                    assert not clipped,(width,clipped)
                b.size(390,844)
                b.shot("demo-project-mobile")
                b.size(1440,920)
                figure_review(b)
                b.script("document.querySelector('.openPair').click()")
                b.wait("g('parallel').open && document.querySelectorAll('.pairReader canvas').length>=2")
                b.shot("demo-compare")
                b.script("window.comparePage=document.querySelector('.pairReader canvas');g('pairLanguage').click()")
                b.wait("g('parallel').open&&window.comparePage.isConnected&&g('pairLock').textContent.includes('已同步')")
                b.script("g('pairLanguage').click()")
                b.wait("g('pairLock').textContent.includes('Sync')&&window.comparePage.isConnected")
                b.script("g('pairClose').click();location.href=document.querySelector('.paperCard .openPaper').href")
                b.wait("g('book')?.querySelector('canvas') && g('page').value==='1'")
                assert b.script("return performance.getEntriesByType('resource').every(e=>e.name.startsWith(location.origin+'/')||e.name.startsWith('blob:'))")
                b.shot("demo-reader")
                paper_review(b)
                assert b.script("return g('source').textContent.includes('source') && g('find').title.includes('Find')")
                b.size(390,844)
                b.wait("['body','width'].includes(g('zoom').value) && g('book').querySelector('canvas')")
                b.shot("demo-reader-mobile")
                b.script("g('zoom').value='1.25';g('zoom').dispatchEvent(new Event('change'))")
                b.size(910,750)
                b.wait("g('zoom').value==='1.25' && g('page').value==='1'")
                b.script("g('next').click();g('compare').click()")
                b.wait("g('page').value==='2'&&g('confirmVersion')&&g('book').querySelector('[data-page=\"2\"] canvas')")
                b.script("""window.pdfPage=g('book').querySelector('[data-page="2"] canvas');g('language').click()""")
                b.wait("window.pdfPage?.isConnected && g('page').value==='2' && g('zoom').value==='1.25' && g('confirmVersion').textContent.includes('确认此版')")
                b.script("g('language').click()")
                b.wait("window.pdfPage?.isConnected && document.documentElement.lang==='en' && g('query').placeholder.includes('Find')")
                b.request("/refresh",{})
                b.wait("g('book')?.querySelector('canvas') && g('page').value==='2' && g('zoom').value==='1.25' && document.documentElement.lang==='en'")
        finally:
            if service.poll() is None:
                service.terminate()
            service.wait(10)
        assert list(tmp.iterdir())==[]
        assert (original/"library.json").read_text()=="no live library allowed"
        print("Demo verified. Only loopback, 3 projects, PDF comparison, no personal catalog access or leftover session files.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots",type=Path)
    parser.add_argument("--script",type=Path,default=ROOT/"texview.py")
    parser.add_argument("--browser",choices=("firefox","chromium"),default="firefox")
    options=parser.parse_args()
    run(Chromium if options.browser=="chromium" else Firefox,options.screenshots,options.script.resolve())
