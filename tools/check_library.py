#!/usr/bin/env python3
"""Run the real project shelf and PDF reader offline in a private Firefox or Chromium profile."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from urllib.parse import urlencode

from check_browser import Chromium, Firefox, ROOT, example_paper, paged_pdf, tv, until


def cli(*parts):
    return json.loads(subprocess.check_output([sys.executable,"-B",ROOT/"texview.py",*parts,"--json"],
                                              timeout=20))


def test(b, http, app, tmp):
    base=f"http://127.0.0.1:{http.server_port}/"
    ticket=app.auth.ticket()
    b.size(1400,926)
    b.request("/url",{"url":base+"?"+urlencode({"ticket":ticket})})
    b.wait("g('emptyShelf')?.innerText.includes('第一篇')")
    assert b.script("return !location.search && !document.cookie")
    if b.script("return document.documentElement.dataset.theme==='dark'"):
        b.script("g('appearance').click()")
    b.shot("00-empty")
    b.script("g('addPaper').click()")
    b.wait("g('sheet').open && g('details').querySelector('textarea').value.includes('texview') && g('details').innerText.includes('Agent')")
    b.shot("01-add")
    for kind,filename,keyword in (("tex","主稿.tex","--main"),("word","paper.docx","--docx"),("pdf","build/输出.pdf","只登记")):
        b.script("""g('details').querySelector('[data-kind='+arguments[0]+']').click();
           const field=g('details').querySelector('input');field.value=arguments[1];field.dispatchEvent(new Event('input'))""",kind,filename)
        assert b.script("const code=g('details').querySelector('textarea').value;return code.includes(arguments[0])&&code.includes(arguments[1])",filename,keyword)
    b.shot("01-add-file")
    # Exercise the complete copy action without accessing the user's clipboard.
    b.script("""Object.defineProperty(navigator,'clipboard',{configurable:true,
      value:{writeText:async text=>window.testCopy=text}});
      g('details').querySelector('button.primary').click()""")
    b.wait("!g('sheet').open && window.testCopy?.includes('build/输出.pdf')")
    assert b.script("return window.testCopy===g('details').querySelector('textarea').value")
    b.script("delete navigator.clipboard;delete window.testCopy")
    # A narrow phone must still show all types, the file name and the copy button.
    b.size(320,760)
    b.script("g('addPaper').click();g('details').querySelector('[data-kind=word]').click()")
    assert b.script("""return g('sheet').scrollWidth<=g('sheet').clientWidth+1&&
        [...g('details').querySelectorAll('button,input,textarea')].every(el=>{
            const r=el.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1&&r.width>0})""")
    b.shot("01-add-mobile")
    b.script("g('cancel').click()")
    b.size(1400,926)
    folder=tmp/"article"
    rebuild=example_paper(folder)
    t=time.monotonic()
    first=cli("add",folder,"--main","paper.tex","--pdf","build/experiment.pdf","--name","城市河流监测 · 论文修订稿")
    b.wait("g('items').childElementCount===1",9)
    print("New registration visible in %.1fs"%(time.monotonic()-t),flush=True)
    b.wait("g('featured').querySelector('img') && g('items').querySelector('img')")
    b.script("g('toast').hidden=true")
    b.shot("02-single")
    assert b.script("return g('items').querySelector('a.paperName').target==='_blank'")
    gallery=b.script("return g('items').querySelector('.figureLink').href")
    assert gallery==base+first["href"][1:]+"#figures"
    doc=tmp/"另一个项目"
    doc.mkdir()
    second=doc/"systems.pdf"
    second.write_bytes(paged_pdf(["Intro","Results","Discussion","End"],graphic="Intro"))
    two=cli("add",second,"--name","Graph Learning for Sparse Observations")
    (doc/"revision.tex").write_text(r"\documentclass{article}")
    cli("add",doc/"revision.tex","--name","不确定性分析 · 补充材料")
    (doc/"note.pdf").write_bytes((folder/"build/experiment.pdf").read_bytes())
    (doc/"note.tex").write_text(r"\documentclass{article}")
    cli("add",doc/"note.tex","--name","长期观测数据的季节变化与区域差异")
    b.wait("g('items').childElementCount===4")
    b.wait("document.querySelectorAll('#items .loaded').length===3")
    home=b.request("/window")
    def open_paper(ident):
        previous=set(b.request("/window/handles"))
        target=b.request("/element",{"using":"css selector","value":f'.entry[data-id="{ident}"] .paperName'})
        b.request("/element/"+next(iter(target.values()))+"/click",{})
        handle=next(iter(until(lambda:set(b.request("/window/handles"))-previous)))
        b.request("/window",{"handle":handle})
        b.wait("g('book')?.querySelector('canvas') && g('page').value==='1'")
        return handle
    paper_tab=open_paper(first["id"])
    b.script("g('next').click()")
    b.wait("g('page').value==='2'")
    b.request("/window",{"handle":home})
    b.wait("g('featured')?.innerText.includes('第 2 页')")
    other_tab=open_paper(two["id"])
    assert b.script("return g('mainName').textContent==='systems.pdf'")
    b.request("/window",{"handle":paper_tab})
    b.wait("g('page').value==='2' && g('mainName').textContent==='experiment.pdf'")
    b.script("g('prev').click()")
    b.wait("g('page').value==='1'")
    time.sleep(.5)
    for handle in (other_tab,paper_tab):
        b.request("/window",{"handle":handle})
        b.request("/window",method="DELETE")
    b.request("/window",{"handle":home})
    print("Two publication tabs kept separate selections and pages alongside the project shelf.",flush=True)

    b.request("/url",{"url":gallery})
    b.wait("g('modal').open && g('modal').dataset.view==='figures' && g('book').querySelector('canvas')")
    assert b.script("return !g('libraryHome').hidden && g('source').hidden && g('build').hidden")
    b.script("g('modal').close();g('next').click()")
    b.wait("g('page').value==='2'")
    time.sleep(.6)
    before=b.script("return g('download').href")
    rebuild()
    b.wait("g('download').href!=="+json.dumps(before)+" && g('book').querySelector('canvas')")
    time.sleep(.6)
    b.wait("g('page').value==='2'")
    b.shot("03-reader")
    for width in (320,390,761,786,940,1024):
        b.size(width,824)
        assert b.script("""return ['libraryHome','download','galleryButton','more'].every(id=>{
            const r=g(id).getBoundingClientRect();return r.left>=0&&r.width>0&&r.right<=innerWidth+.1
        }) && g('top').scrollWidth<=innerWidth+1"""),width
    b.size(1400,926)
    b.script("g('libraryHome').click()")
    b.wait("g('featured')?.innerText.includes('第 2 页') && g('items').childElementCount===4")
    b.script("g('items').querySelector('.star').click()")
    b.wait("g('items').querySelector('.star[aria-pressed=true]') && g('featured').querySelector('img')")
    b.shot("04-list")
    b.script("document.querySelector('[data-filter=starred]').click()")
    b.wait("g('items').childElementCount===1")
    b.script("document.querySelector('[data-filter=all]').click();g('filter').value='sparse';g('filter').dispatchEvent(new Event('input'))")
    b.wait("g('items').childElementCount===1 && g('items').firstChild.dataset.id==="+json.dumps(two["id"]))
    b.script("g('items').querySelector('.more').click()")
    b.wait("!g('options').hidden")
    b.script("[...g('options').children].find(x=>x.textContent.includes('修改显示')).click()")
    b.wait("g('sheet').open")
    b.script("g('details').querySelector('input').value='Sparse · 新标题';g('details').querySelector('button').click()")
    b.wait("g('items').textContent.includes('新标题')")
    b.script("g('filter').value='';g('filter').dispatchEvent(new Event('input'));document.querySelector('button[data-view=grid]').click();g('toast').hidden=true")
    b.wait("g('items').querySelectorAll('img').length===3")
    b.shot("05-grid")
    b.script("[...document.querySelectorAll('.entry')].filter(n=>n.querySelector('.getPdf')).slice(0,2).forEach(n=>n.querySelector('input').click())")
    b.wait("!g('batch').hidden&&!g('batchAll').disabled")
    for control,name in (("batchAll","texview-2-figures.zip"),("batchPDF","texview-2.zip")):
        btn=b.request("/element",{"using":"css selector","value":"#"+control})
        b.request("/element/"+next(iter(btn.values()))+"/click",{})
        path=b.download_dir/name
        try:
            until(lambda: path.is_file() and zipfile.is_zipfile(path), 9)
        except AssertionError:
            found=[str(p.relative_to(tmp)) for p in tmp.rglob("*.zip")]
            raise AssertionError((name,found,b.script("return g('toast').textContent"))) from None
        print("Downloaded",name,flush=True)
        with zipfile.ZipFile(path) as download:
            paths=download.namelist()
            assert sum(x.endswith(".pdf") and "figures/" not in x for x in paths)==2,paths
            assert any("figures/" in x for x in paths)==(control=="batchAll"),paths
            assert not download.testzip()
        b.wait("!g('batchAll').disabled")
    b.script("g('batchMove').click()")
    b.wait("g('items').childElementCount===2 && g('toast').textContent.includes('撤销')")
    assert len([x for x in cli("projects") if x["archived"]])==2
    b.script("document.querySelector('[data-filter=archived]').click()")
    b.wait("g('items').childElementCount===2 && g('headingText').innerText.includes('归档')")
    b.shot("06-archive")
    b.script("g('selectAll').click();g('batchMove').click()")
    b.wait("g('items').childElementCount===0 && g('emptyShelf').textContent.includes('归档')")
    b.script("document.querySelector('[data-filter=all]').click();g('appearance').click();g('toast').hidden=true")
    b.wait("g('items').childElementCount===4")
    b.shot("07-dark")
    b.script("g('appearance').click();document.querySelector('button[data-view=list]').click()")
    for w in (1000,785,720,585,390,355,320):
        b.size(w,828)
        bad=b.script("""return ['workspace','bar','rail','content','shelf','heading','items'].filter(id=>g(id).scrollWidth>g(id).clientWidth+1)""")
        assert not bad,(w,bad)
        assert b.script("return [...document.querySelectorAll('#featured a')].every(a=>a.getBoundingClientRect().right<=g('featured').getBoundingClientRect().right)"),w
        if w in (785,390,320):
            b.shot("08-library-"+str(w))
    b.script("g('items').querySelector('input').click()")
    b.wait("!g('batch').hidden")
    assert b.script("return g('batch').getBoundingClientRect().left>=0 && g('batch').getBoundingClientRect().right<=innerWidth")
    b.script("g('clear').click();g('items').querySelector('.more').click()")
    b.shot("09-menu")
    assert b.script("return !g('options').hidden&&g('options').getBoundingClientRect().right<=innerWidth")
    assert b.script("return performance.getEntriesByType('resource').every(e=>e.name.startsWith(location.origin+'/')||e.name.startsWith('blob:'))")
    b.request("/url",{"url":base+two["href"][1:]})
    b.wait("g('book')?.querySelector('canvas') && g('page').value==='1'")
    b.shot("10-mobile-reader")
    b.request("/url",{"url":base+first["href"][1:]})
    b.wait("g('book')?.querySelector('canvas') && g('page').value==='2'")
    cli("remove",first["id"])
    b.wait("g('empty').textContent.includes('暂时不可用')")
    assert b.script("return !g('book').querySelector('canvas') && !g('libraryHome').hidden")
    print("Verified hot registration, authentication, two documents, reading position, gallery, bulk ZIP, archive/restore, rename, dark theme and mobile layouts.",flush=True)


def run(captures, browser_type=Firefox):
    with tempfile.TemporaryDirectory(prefix="texview-library-browser-") as work:
        tmp=Path(work)
        os.environ["TEXVIEW_HOME"]=str(tmp/"state")
        app=tv.App(tv.options(["library","--port","0","--organize"]))
        with tv.Server(("127.0.0.1",0),tv.H) as http:
            http.app=app
            thread=threading.Thread(target=http.serve_forever,daemon=True)
            thread.start()
            app.start()
            try:
                browser=browser_type(tmp,captures)
                browser.download_dir=tmp/"downloads"
                browser.download_dir.mkdir()
                with browser.running() as b:
                    if isinstance(b, Chromium):
                        b.devtools('Browser.setDownloadBehavior', behavior='allow', downloadPath=str(b.download_dir))
                    test(b,http,app,tmp)
            finally:
                app.close()
                http.shutdown()
                thread.join(3)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots",type=Path)
    parser.add_argument("--browser", choices=("firefox", "chromium"), default="firefox")
    args = parser.parse_args()
    run(args.screenshots, Chromium if args.browser == "chromium" else Firefox)
