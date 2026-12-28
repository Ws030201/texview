#!/usr/bin/env python3
"""Interaction regressions from the multi-paper design review. Only temporary data."""
import argparse
import json
import time
import zipfile
from pathlib import Path
from urllib.parse import urlencode

from check_library import Chromium, Firefox, cli, paged_pdf, run, until


def fixtures(tmp):
    project=tmp/"River study"
    (project/"zh").mkdir(parents=True)
    (project/"extra").mkdir()
    (project/"paper.pdf").write_bytes(paged_pdf(["Intro","Method","Results"]))
    (project/"zh/main.pdf").write_bytes(paged_pdf(["Intro","Method","Results","References"]))
    (project/"extra/main.pdf").write_bytes(paged_pdf(["A","B"]))
    (project/"notes.md").write_text("# Sampling\n\nOffline notes.")
    (project/"data.csv").write_text("n,y\n1,2\n")
    for k in range(4):
        (project/f"fig{k}.pdf").write_bytes(paged_pdf(["River"],graphic="River"))
    (project/"paper.tex").write_text(r"\documentclass{article}"+"\n"+
        "\n".join(r"\begin{figure}\includegraphics{fig%d.pdf}\caption{River %d}\end{figure}"%(i,i+1)
                  for i in range(4))+r"\begin{table}\caption{Stations}\end{table}")
    primary=cli("add",project,"--main","paper.tex","--name","河流监测 · 英文主稿")
    translation=cli("add",project,"--pdf","zh/main.pdf","--name","河流监测 · 中文译稿")
    extra=cli("add",project,"--pdf","extra/main.pdf","--name","采样附录")
    cli("add",project,"--project","--name","河流监测与水质评估")
    return project,primary,translation,extra


def query(b,text):
    b.script("g('filter').value=arguments[0];g('filter').dispatchEvent(new Event('input'))",text)


def pick(b,doc):
    b.script("""[...document.querySelectorAll('.paperCard')].find(c=>c.dataset.id===arguments[0])
      .querySelector('input').click()""",doc["id"])


def check(b,http,app,tmp):
    base=f"http://127.0.0.1:{http.server_port}/"
    root,primary,translation,extra=fixtures(tmp)
    app.scan()
    b.size(1366,768)
    b.request("/url",{"url":base+"?"+urlencode({"ticket":app.auth.ticket()})+primary["project_href"][1:]})
    b.wait("document.querySelectorAll('.paperCard .pageCount:not(:empty)').length===3 && document.querySelectorAll('.figures .assetCard').length===4")
    b.script("g('toast').hidden=true")
    b.wait("g('projectSpace').textContent.includes('待重新编译')")
    assert b.script("return !g('projectSpace').textContent.includes('阅读最新稿')&&g('projectSpace').textContent.includes('查看现有 PDF')")
    b.shot("project-review")
    query(b,"中文")
    b.wait("document.querySelectorAll('.paperCard').length===1")
    assert b.script("return document.querySelector('.readProject').search==='?p='+arguments[0]&&!document.querySelector('.openPair')",translation["id"])
    assert b.script("return document.querySelector('.getPdf').search.includes('p='+arguments[0])",translation["id"])
    b.script("""Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>window.copied=value}});
        document.querySelector('.paperLink').click()""")
    b.wait("window.copied")
    assert b.script("return window.copied===location.origin+'/?p='+arguments[0]",translation["id"])
    b.script("delete navigator.clipboard;g('toast').hidden=true;document.querySelector('.projectBundle').click()")
    b.wait("g('confirmDownload') && document.querySelectorAll('.zipSection').length===3")
    assert b.script("""return g('details').textContent.includes('2 篇不在当前结果')&&
        g('details').textContent.includes('4 张插图')&&g('details').textContent.includes('captions.json')&&
        g('details').textContent.includes('待重新编译')""")
    b.shot("zip-plan")
    # Change the paper between preview and confirmation. Never download a new member silently.
    original=root/"extra/main.pdf"
    original.write_bytes(paged_pdf(["A","Revised B"]))
    app.scan()
    b.script("g('confirmDownload').click()")
    b.wait("g('details').querySelector('.accessError:not([hidden])')")
    assert not list(b.download_dir.glob("*.zip"))
    b.script("g('cancel').click()")
    query(b,"no such paper")
    assert b.script("return !document.querySelector('.readProject,.openPair,.paperCard')")
    query(b,"中文")
    pick(b,translation)
    query(b,"附录")
    pick(b,extra)
    b.wait("g('selected').textContent.includes('2 篇 · 1 篇不在结果中') && !g('batchPair').hidden")
    b.script("window.beforeHash=location.hash;g('language').click()")
    b.wait("window.beforeHash===location.hash && g('filter').value==='附录' && g('selected').textContent.includes('2 selected') && !g('batchPair').hidden")
    assert b.script("return document.querySelector('.paperCard .paperName').textContent==='采样附录'")
    b.script("g('language').click()")
    b.wait("g('selected').textContent.includes('2 篇 · 1 篇不在结果中')")
    b.script("g('batchPDF').click()")
    b.wait("g('confirmDownload') && document.querySelectorAll('.zipSection').length===2")
    b.script("g('confirmDownload').click()")
    archive=b.download_dir/"texview-2.zip"
    until(lambda:archive.exists() and zipfile.is_zipfile(archive))
    with zipfile.ZipFile(archive) as z:
        assert [z.read(name) for name in z.namelist()]==[(root/"zh/main.pdf").read_bytes(),original.read_bytes()]
    print("A1, A2, A4, B1, C3 · exact PDF bytes in order, change rejection, filtered targets, stale and direct link",flush=True)
    b.script("g('toast').hidden=true;g('batchPair').click()")
    b.wait("g('parallel').open && !g('pairLock').disabled")
    assert b.script("return [...document.querySelectorAll('.sideDoc')].map(s=>s.value)")==[translation["id"],extra["id"]]
    assert b.script("return [...document.querySelectorAll('.sideTotal')].map(s=>s.textContent)")==["/ 4","/ 2"]
    b.wait("[...document.querySelectorAll('.pairReader')].every(d=>d.querySelector('canvas'))")
    # Dispatch the exact browser event used by trackpad pinch / Ctrl + wheel.
    b.script("""const d=document.querySelector('.pairReader');window.beforeWidth=d.querySelector('canvas').getBoundingClientRect().width;
      d.dispatchEvent(new WheelEvent('wheel',{ctrlKey:true,deltaY:-50,cancelable:true,bubbles:true}))""")
    b.wait("""g('pairZoom').value!=='width' && [...document.querySelectorAll('.pairReader')].every(d=>
      d.querySelector('canvas')?.getBoundingClientRect().width>window.beforeWidth)""")
    b.script("g('pairLock').click()")
    assert b.script("return g('pairLock').textContent.includes('独立滚动') && g('pairSwitch').textContent.includes('附录')")
    b.script("g('pairClose').click()")
    query(b,"")
    b.script("document.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true}))")
    b.wait("g('jump').open")
    b.script("""g('jumpQuery').value='对照阅读';g('jumpQuery').dispatchEvent(new Event('input'))""")
    b.wait("g('jumpResults').querySelector('.jumpItem')")
    b.script("g('jumpResults').querySelector('.jumpItem').click()")
    b.wait("g('parallel').open && !g('pairLock').disabled")
    assert b.script("return [...document.querySelectorAll('.sideDoc')].map(s=>s.value)")==[translation["id"],extra["id"]]
    b.script("g('pairClose').click();g('clear').click();document.querySelector('.openPair').click()")
    b.wait("g('sheet').open && g('details').querySelector('.choosePair')")
    assert b.script("return g('details').querySelector('.primary').disabled")
    b.script("g('cancel').click()")
    print("A3, B5, C2 · comparison IDs and page counts, both zoomed, visible link status and mobile names",flush=True)
    b.script("document.querySelector('[data-tab=figures]').click()")
    b.wait("location.hash.includes('tab=figures') && !document.querySelector('.paperCard')")
    b.script("document.querySelector('.assetCard').click()")
    b.wait("g('assetPreview').open && g('assetStrip').querySelectorAll('.stripTile').length>=2")
    b.script("window.previewEntries=history.length;g('assetStrip').children[1].click();history.back()")
    closed="!g('assetPreview').open && location.hash.includes('tab=figures') && document.activeElement.matches('.assetCard')"
    b.wait(closed)
    b.script("history.forward()")
    b.wait("g('assetPreview').open && history.state?.asset")
    assert b.script("return history.length===window.previewEntries")
    b.script("history.back()")
    b.wait(closed)
    b.script("history.back()")
    b.wait("document.querySelector('.paperCard') && !location.hash.includes('tab=figures')")
    results=[]
    for w,h in ((1366,768),(1024,768),(844,390),(768,1024),(683,384),(430,932),(390,844),(360,740),(320,568)):
        actual=b.size(w,h)
        metrics=b.script("""const rect=s=>document.querySelector(s).getBoundingClientRect();
            const overflow=[...document.querySelectorAll('#workspace,#content,#bar,.paperActions,.projectIntro,.projectFilters,.paperCard')].filter(n=>n.scrollWidth>n.clientWidth+1);
            const touch=[...document.querySelectorAll('.paperActions a,.paperActions button,.selectBox:has(input),#bar button,.projectTop button')].map(n=>n.getBoundingClientRect()).filter(r=>r.width&&r.height&&r.y<innerHeight);
            return {card:Math.round(rect('.paperCard').top),action:Math.round(rect('.paperCard .openPaper').bottom),
              clipped:overflow.map(n=>n.id||n.className),target:Math.round(Math.min(...touch.map(r=>Math.min(r.width,r.height))))}""")
        results.append({"viewport":actual,**metrics})
        if w in (320,390,844):
            b.shot("project-"+str(w))
        assert not metrics["clipped"] and metrics["action"]<=actual[1],results[-1]
        if w<=760:
            assert metrics["target"]>=40,results[-1]
    print("B3, B4, C4 · one Back per preview and responsive layout",json.dumps(results),flush=True)
    b.size(1366,768)
    b.script("g('backProjects').click()")
    b.wait("!g('shelfPage').hidden && document.querySelector('.entry .more')")
    b.script("document.querySelector('.entry .more').click();window.focused=document.activeElement")
    for n,name in enumerate(("Coastal observations","Reading notes","Small sample methods","Methods appendix","Data curation","Writing workshop")):
        folder=tmp/name
        folder.mkdir()
        (folder/"report.pdf").write_bytes(paged_pdf(["Overview","Findings"]))
        cli("add",folder/"report.pdf","--name",name)
    time.sleep(3.4)
    assert b.script("return !g('options').hidden && document.activeElement===window.focused")
    b.script("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))")
    b.wait("g('items').childElementCount===7")
    b.script("document.querySelector('[data-view=list].square').click();g('toast').hidden=true")
    for w,h,n in ((1366,768,5),(390,844,3),(320,568,1)):
        b.size(w,h)
        count=b.script("""return [...document.querySelectorAll('.entry .paperName')]
          .filter(el=>el.getBoundingClientRect().bottom<=innerHeight).length""")
        b.shot("shelf-"+str(w))
        assert count>=n,(w,count)
    assert b.script("return performance.getEntriesByType('resource').every(e=>e.name.startsWith(location.origin+'/')||e.name.startsWith('blob:'))")
    print("B2, C1 · menu focus survived six incoming projects, shelf density met at all three widths",flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots",type=Path)
    parser.add_argument("--browser",choices=("firefox","chromium"),default="firefox")
    args=parser.parse_args()
    run(args.screenshots,Chromium if args.browser=="chromium" else Firefox,check)
