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


def verify_bundle_retry(b, folder):
    """Cancel a slow plan and reject changed files before the next real download."""
    # Only the first planning request is delayed. Every subsequent request is real.
    b.script("""
        const original = window.fetch;
        window.fetch = function(url, options) {
          if (!String(url).startsWith('/api/bundle/plan?')) return original(url, options);
          window.fetch = original;
          window.planSignal = options.signal;
          return new Promise((_, reject) => options.signal.addEventListener('abort', () => {
            reject(new DOMException('cancelled', 'AbortError'));
          }, {once:true}));
        };
        g('batchPDF').click();
    """)
    b.wait("g('sheet').open && window.planSignal && g('batchPDF').disabled")
    b.script("g('sheet').close()")
    b.wait("window.planSignal.aborted && !g('batchPDF').disabled")
    b.script("""
        window.coverVersions = () => Array.from(document.querySelectorAll('.papers .paperCover'),
                                                n => n.dataset.key).sort().join();
        window.beforeChange = window.coverVersions();
        g('batchPDF').click();
    """)
    b.wait("g('sheet').open && g('confirmDownload') && !g('confirmDownload').disabled")
    # A new inode with identical content must still invalidate an old ZIP selection.
    source = folder / "lab/appendix.pdf"
    temporary = source.with_suffix(".new")
    temporary.write_bytes(source.read_bytes())
    temporary.replace(source)
    b.script("g('confirmDownload').click()")
    b.wait("g('sheet').open && g('confirmDownload').hidden && !g('details').querySelector('.accessError').hidden")
    assert not (b.download_dir / "texview-2.zip").exists()
    b.script("g('sheet').close()")
    b.wait("window.coverVersions() !== window.beforeChange && !g('batchPDF').disabled")
    print("Cancelled ZIP planning and rejected a changed selection before retry.", flush=True)


def compare_papers(b,folder):
    b.script("document.querySelector('.openPair').click()")
    b.wait("g('parallel').open && document.querySelectorAll('.pairReader canvas').length>=2 && !g('pairLock').disabled")
    assert b.script("return [...document.querySelectorAll('.sideTotal')].map(n=>n.textContent)")==["/ 3","/ 2"]
    b.shot("02-parallel")
    # Go to an intermediate scroll ratio using a real scroll event, then set a manual offset.
    b.script("const a=document.querySelector('.pairReader');a.scrollTop=(a.scrollHeight-a.clientHeight)*.2")
    b.wait("Math.abs((n=>n.scrollTop/(n.scrollHeight-n.clientHeight))(document.querySelectorAll('.pairReader')[1])-.2)<.015")
    b.script("g('pairLock').click();const b=document.querySelectorAll('.pairReader')[1];b.scrollTop=(b.scrollHeight-b.clientHeight)*.4")
    time.sleep(.22)
    b.script("g('pairLock').click();const a=document.querySelector('.pairReader');a.scrollTop=(a.scrollHeight-a.clientHeight)*.3")
    b.wait("Math.abs((n=>n.scrollTop/(n.scrollHeight-n.clientHeight))(document.querySelectorAll('.pairReader')[1])-.5)<.02")
    b.script("const a=document.querySelector('.sidePage');a.focus();a.value=1;a.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter'}))")
    b.wait("document.querySelector('.sidePage').value==='1'")
    b.script("document.querySelector('.sideNext').click();document.querySelector('.sideNext').click()")
    b.wait("document.querySelectorAll('.sidePage')[1].value==='2'")
    b.script("g('pairLock').click();document.querySelector('.sidePrev').click()")
    b.wait("document.querySelector('.sidePage').value==='2' && g('pairLock').getAttribute('aria-pressed')==='false'")
    b.script("document.querySelector('.sidePrev').click()")
    b.wait("document.querySelector('.sidePage').value==='1' && document.querySelectorAll('.sidePage')[1].value==='2'")
    for width in (760,390,320):
        b.size(width,824)
        assert b.script("""return [...document.querySelectorAll('#parallel header,.sideBar,.readingPane')].every(n=>
          n.scrollWidth<=n.clientWidth+1)&&document.querySelectorAll('.readingPane[inert]').length===1"""),width
    b.size(390,824)
    b.script("g('pairSwitch').lastChild.click()")
    b.wait("document.querySelector('.readingPane.current .sidePage').value==='2' && document.querySelector('.readingPane.current canvas')")
    b.shot("02-parallel-mobile")
    b.script("g('pairSwitch').firstChild.click()")
    b.wait("document.querySelector('.readingPane.current .sidePage').value==='1'")
    b.size(1400,926)
    b.script("g('pairSwap').click()")
    b.wait("document.querySelector('.sidePage').value==='2' && document.querySelectorAll('.sidePage')[1].value==='1'")
    b.script("g('pairLarger').click();g('pairZoom').value='page';g('pairZoom').dispatchEvent(new Event('change'))")
    b.wait("document.querySelector('.sidePage').value==='2' && document.querySelectorAll('.pairReader canvas').length>=2")
    # Replacing one file must not bounce the comparison to page one.
    disk=folder/"lab/appendix.pdf"
    old=disk.read_bytes()
    disk.write_bytes(paged_pdf(["New appendix","Measurements","Details"]))
    b.wait("!g('pairMessage').hidden && g('pairMessage').querySelector('button')")
    b.script("g('pairMessage').querySelector('button').click()")
    b.wait("g('pairMessage').hidden && document.querySelector('.sideTotal').textContent==='/ 3' && document.querySelector('.sidePage').value==='2'")
    b.script("g('pairClose').click()")
    b.wait("!g('parallel').open && !document.querySelector('.pairReader')")
    assert b.script("return !Object.keys(localStorage).some(k=>k.startsWith('texview.2.read:'))")
    disk.write_bytes(old)
    b.wait("document.querySelector('.papers .paperCard:nth-child(2) .pageCount')?.textContent==='2 页'")
    print("Unequal PDF lengths, scroll lock, independent mobile positions, swapping and hot replacement passed.",flush=True)


def project_controls(b,first):
    b.script("g('paperFilter').value=arguments[0];g('paperFilter').dispatchEvent(new Event('change'))",first["id"])
    b.wait("location.hash.includes('paper=') && document.querySelectorAll('.paperCard').length===1 && document.querySelectorAll('.figures .assetCard').length===3")
    b.script("document.querySelector('.categoryTabs [data-tab=figures]').click()")
    b.wait("document.querySelectorAll('.figures .assetCard').length===3 && !document.querySelector('.paperCard')")
    assert b.script("return g('paperFilter').value===arguments[0]",first["id"])
    b.script("""Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>window.copiedLink=value}});
        document.querySelector('.copyProject').click()""")
    b.wait("window.copiedLink")
    assert b.script("return window.copiedLink===location.origin+'/#project='+arguments[0]+'&tab=figures&paper='+arguments[1]",
                    first["project_id"],first["id"])
    b.script("delete navigator.clipboard;delete window.copiedLink;g('toast').hidden=true;g('paperFilter').value='';g('paperFilter').dispatchEvent(new Event('change'))")
    b.wait("document.querySelectorAll('.figures .assetCard').length===4")
    b.script("document.querySelector('.categoryTabs [data-tab=overview]').click()")
    b.wait("document.querySelectorAll('.paperCard').length===2")
    b.script("""document.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true}));
        const f=g('jumpQuery');f.value='estimates running';f.dispatchEvent(new Event('input'))""")
    b.wait("g('jump').open && g('jumpResults').querySelectorAll('.jumpItem').length===1")
    b.script("g('jumpQuery').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter'}))")
    b.wait("g('assetPreview').open && g('assetBody').querySelector('canvas') && !g('jump').open")
    b.script("g('assetClose').click()")
    print("Per-paper filtering, credential-free link and caption picker passed.",flush=True)


def quick_navigation(b,first,other,base):
    # Browsing another project should not change what "Continue reading" opens.
    b.script("location.hash=arguments[0]",other["project_href"][1:])
    b.wait("document.querySelectorAll('.paperCard').length===3")
    b.script("g('backProjects').click()")
    b.wait("!g('shelfPage').hidden && g('featured').querySelector('.read')")
    assert b.script("return g('featured').querySelector('.read').href===arguments[0]",base+first["href"][1:])
    b.script("g('navToggle').click()")
    assert b.script("return g('rail').clientWidth<100 && g('navToggle').getAttribute('aria-expanded')==='false'")
    b.script("g('navToggle').click();document.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true}))")
    b.wait("g('jump').open && document.activeElement===g('jumpQuery') && document.querySelector('.jumpItem')")
    b.shot("05-jump")
    old=b.script("return g('jumpQuery').getAttribute('aria-activedescendant')")
    b.script("g('jumpQuery').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown'}))")
    assert b.script("return g('jumpQuery').getAttribute('aria-activedescendant')!==arguments[0]",old)
    b.script("const f=g('jumpQuery');f.value='systems SPARSE';f.dispatchEvent(new Event('input'))")
    assert b.script("return g('jumpResults').querySelector('.jumpItem').href===arguments[0]",base+other["href"][1:])
    b.script("g('jumpQuery').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))")
    b.wait("!g('jump').open")
    b.script("g('quick').click();const f=g('jumpQuery');f.value='图学习';f.dispatchEvent(new Event('input'))")
    b.wait("g('jumpResults').querySelector('a[href^=\"#project=\"]')")
    b.script("g('jumpQuery').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter'}))")
    b.wait("document.querySelectorAll('.paperCard').length===3")
    b.script("g('backProjects').click()")
    b.wait("!g('shelfPage').hidden")
    print("Recent document, collapsible sidebar, keyboard navigation and cross-project search passed.", flush=True)


def updated_filter(b,second):
    # An actual file replacement should be flagged only after the first visit.
    second.write_bytes(paged_pdf(["Intro","Measurements","Results","Discussion","End"],graphic="Results"))
    b.wait("!document.querySelector('[data-filter=updates]').hidden && document.querySelector('.entry.hasUpdate')")
    b.script("document.querySelector('[data-filter=updates]').click()")
    b.wait("g('items').childElementCount===1 && g('items').textContent.includes('阅读新版')")
    b.size(320,804)
    assert b.script("return g('rail').scrollWidth<=g('rail').clientWidth+1")
    b.size(1400,926)
    b.shot("05-updates")
    b.script("document.querySelector('[data-filter=all]').click()")
    b.wait("g('items').childElementCount===2")
    print("A replaced PDF was found in the local updates filter.",flush=True)


def test(b, http, app, tmp):
    base=f"http://127.0.0.1:{http.server_port}/"
    ticket=app.auth.ticket()
    b.size(1400,926)
    b.request("/url",{"url":base+"?"+urlencode({"ticket":ticket})})
    b.wait("g('emptyShelf')?.innerText.includes('第一个项目')")
    assert b.script("return !location.search && !document.cookie")
    if b.script("return document.documentElement.dataset.theme==='dark'"):
        b.script("g('appearance').click()")
    b.shot("00-empty")
    b.script("g('addPaper').click()")
    b.wait("g('sheet').open && g('details').querySelector('textarea').value.includes('texview') && g('details').innerText.includes('Agent')")
    assert b.script("return g('details').querySelector('textarea').value.includes('--project')")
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
    print("New project visible in %.1fs"%(time.monotonic()-t),flush=True)
    b.wait("g('items').querySelector('img')")
    b.script("g('toast').hidden=true")
    b.shot("02-single")
    assert b.script("return g('items').querySelector('a.paperName').hash===arguments[0]",first["project_href"][1:])
    b.script("g('items').querySelector('.paperName').click()")
    b.wait("!g('projectSpace').hidden && g('projectSpace').querySelector('.paperCard img') && g('projectSpace').querySelector('.figures canvas')")
    gallery=b.script("return g('projectSpace').querySelector('.figureLink').href")
    assert gallery==base+first["href"][1:]+"#figures"
    b.shot("02-pinned")
    (folder/"assets/means.pdf").unlink()
    (folder/"lab").mkdir()
    (folder/"lab"/"run.csv").write_text('Batch,Method,Error\n1,"Trial A",0.125\n2,"Trial B",0.03\n')
    (folder/"lab"/"分析笔记.md").write_text("# Observation log\n\n- Section 2\n- Methods\n\n"
        "![x](https://example.invalid/private.png)\n\n<script>window.injected=1</script>")
    supplement=tmp/"supplement.tex"
    supplement.write_text(r"""\documentclass[11pt]{article}
\usepackage[margin=1in]{geometry}
\usepackage{graphicx}
\title{Supplementary Measurements}
\author{A. Researcher}
\date{}
\begin{document}
\maketitle
\section{Replicating the trial}
For each instrument, we use the same nine sampling intervals. We begin by
checking the distribution of the individual observations, before computing
the running averages in the main text.
\begin{figure}[h]
\centering\includegraphics[width=.85\linewidth]{assets/observations.pdf}
\caption{Raw measurements in both trials.}
\end{figure}
\section{Initial conditions}
The two trajectories differ most in the early part of the experiment.
Changing the starting value lets us separate these differences from
fluctuations that persist throughout the trial.
\clearpage
\section{Measurements by batch}
The bars show the mean of each batch before smoothing. Variation across
batches is larger in the first half of the experiment.
\begin{figure}[h]
\centering\includegraphics[width=.9\linewidth]{assets/means.png}
\caption{Batch averages and sample counts.}
\end{figure}
\end{document}""")
    subprocess.run(["pdflatex","-no-shell-escape","-halt-on-error","-output-directory="+str(tmp),str(supplement)],
                   cwd=folder,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True,timeout=25)
    (tmp/"supplement.pdf").rename(folder/"lab"/"appendix.pdf")
    (folder/"lab"/"summary.png").write_bytes((folder/"assets/means.png").read_bytes())
    grant=cli("add",folder,"--project","--name","城市河流监测与水质评估",
              "--main","paper.tex","--pdf","build/experiment.pdf")
    assert grant["paper_id"]==first["id"]
    assert grant["project_id"]==first["project_id"]
    b.wait("document.querySelectorAll('.paperCard').length===2 && document.querySelectorAll('.figures canvas').length===4")
    b.wait("g('projectSpace').querySelector('.papers img') && g('projectSpace').querySelector('.notes .assetCard')")
    b.shot("02-project")
    project_controls(b,first)
    compare_papers(b,folder)
    b.script("document.querySelectorAll('.paperCard .selectBox input').forEach(c=>c.click())")
    b.wait("g('selected').innerText.includes('2 篇') && g('batchMove').hidden && !g('batchPDF').disabled && !g('batchPair').hidden")
    b.size(320,785)
    assert b.script("return g('batch').scrollWidth<=g('batch').clientWidth+1")
    b.size(1400,926)
    b.script("g('batchPair').click()")
    b.wait("g('parallel').open && !g('pairLock').disabled")
    b.script("g('pairClose').click()")
    b.wait("!g('batch').hidden && g('selected').innerText.includes('2 篇')")
    verify_bundle_retry(b, folder)
    b.script("g('batchPDF').click()")
    b.wait("g('confirmDownload') && document.querySelectorAll('.zipSection').length===2")
    b.script("g('confirmDownload').click()")
    subset=b.download_dir/"texview-2.zip"
    until(lambda:subset.exists() and zipfile.is_zipfile(subset))
    with zipfile.ZipFile(subset) as z:
        assert len(z.namelist())==2 and all(x.endswith(".pdf") for x in z.namelist())
    subset.rename(b.download_dir/"selected-papers.zip")
    b.script("g('clear').click();g('toast').hidden=true")
    b.script("document.querySelector('.figures .assetCard').click()")
    b.wait("g('assetPreview').open && g('assetBody').querySelector('canvas')")
    b.wait("g('assetStrip').querySelectorAll('canvas').length===4 && g('assetCaption').textContent.includes('Running estimates')")
    b.shot("02-figure")
    b.script("g('assetStrip').children[2].click()")
    b.wait("g('assetBody').querySelector('canvas') && g('assetCaption').textContent.includes('Individual observations')")
    b.size(390,824)
    assert b.script("return g('assetPreview').scrollWidth<=g('assetPreview').clientWidth+1")
    b.shot("02-figure-mobile")
    b.script("g('assetBody').querySelector('canvas').dispatchEvent(new MouseEvent('dblclick',{bubbles:true}))")
    assert b.script("return g('assetBody').classList.contains('zoomed')")
    b.script("g('assetZoom').click();g('assetStrip').firstChild.click()")
    b.wait("g('assetCaption').textContent.includes('Running estimates')")
    b.script("""const body=g('assetBody');for(const [type,x] of [['touchstart',220],['touchend',60]]){
      const e=new Event(type);e.touches=e.changedTouches=[{clientX:x,clientY:110}];body.dispatchEvent(e)}""")
    b.wait("g('assetCaption').textContent.includes('Mean signal')")
    b.script("g('assetPreview').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft'}))")
    b.wait("g('assetCaption').textContent.includes('Running estimates')")
    b.size(1400,926)
    b.script("g('assetActions').querySelector('[title=下一张]').click()")
    b.wait("g('assetBody').querySelector('img')")
    # An independent PNG has no manuscript owner and must not borrow a paper's notes.
    b.script("g('assetStrip').lastElementChild.click()")
    b.wait("g('assetBody').querySelector('img') && g('assetInfo').innerText.includes('summary.png') && document.querySelector('.asset-comment')")
    assert b.script("return !g('assetInfo').querySelector('.openContext') && document.querySelector('.asset-comments').hidden")
    b.script("document.querySelector('.asset-comment').click()")
    b.wait("g('commentText') && document.querySelector('.mark-frame canvas')")
    b.script("""g('commentText').value='独立图表意见';g('commentText').dispatchEvent(new Event('input'));
        document.querySelector('.mark-frame').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowUp'}));
        g('saveComment').click()""")
    b.wait("!g('modal').open && !document.querySelector('.asset-comments').hidden")
    b.script("document.querySelector('.asset-comments').click()")
    b.wait("document.querySelector('.reading-note-link')?.innerText.includes('独立图表意见')")
    b.script("""Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:s=>{window.singleFigureCopy=s}}});
        g('modalBody').querySelector('.primary').click()""")
    b.wait("window.singleFigureCopy?.includes('summary.png')")
    assert b.script("return !window.singleFigureCopy.includes('paper.tex') && !window.singleFigureCopy.includes('undefined')")
    b.script("delete navigator.clipboard;g('modalClose').click();g('assetStrip').firstChild.click()")
    b.wait("g('assetCaption').textContent.includes('Running estimates')&&document.querySelector('.asset-comments')?.hidden")
    b.script("g('assetStrip').lastElementChild.click()")
    b.wait("g('assetInfo').innerText.includes('summary.png') && document.querySelector('.asset-comments')?.hidden===false")
    b.script("g('assetClose').click();document.querySelector('.categoryTabs [data-tab=tables]').click()")
    b.wait("document.querySelector('.tables a') && !document.querySelector('.paperCard')")
    assert b.script("return document.querySelector('.tables a').href.includes('#figure=')")
    b.script("document.querySelector('.categoryTabs [data-tab=notes]').click()")
    b.wait("document.querySelector('.notes .assetCard')")
    b.script("document.querySelector('.notes .assetCard').click()")
    b.wait("g('assetPreview').open && g('assetBody').querySelector('.noteText h2')")
    assert b.script("""return !window.injected && !g('assetBody').querySelector('img,script,a') &&
                  g('assetBody').textContent.includes('<script>')""")
    (folder/"lab"/"分析笔记.md").write_text("# New observation log\n\nRevised in another session.")
    b.wait("g('assetBody').innerText.includes('Revised in another session')",9)
    b.script("g('assetClose').click();document.querySelector('.categoryTabs [data-tab=data]').click()")
    b.wait("document.querySelector('.data .assetCard')")
    b.script("document.querySelector('.data .assetCard').click()")
    b.wait("g('assetBody').querySelectorAll('tbody tr').length===2")
    b.script("const f=g('assetBody').querySelector('input');f.value='Trial A';f.dispatchEvent(new Event('input'))")
    assert b.script("return g('assetBody').querySelectorAll('tbody tr:not([hidden])').length===1")
    b.shot("02-csv")
    b.script("g('assetClose').click();document.querySelector('.categoryTabs [data-tab=overview]').click()")
    b.wait("document.querySelectorAll('.paperCard').length===2")
    b.script("g('folderFilter').value='lab';g('folderFilter').dispatchEvent(new Event('change'))")
    b.wait("document.querySelectorAll('.paperCard').length===1 && !document.querySelector('.tables')")
    b.script("g('folderFilter').value='assets';g('folderFilter').dispatchEvent(new Event('change'))")
    b.wait("!document.querySelector('.paperCard') && document.querySelectorAll('.figures .assetCard').length===3")
    b.script("g('folderFilter').value='';g('folderFilter').dispatchEvent(new Event('change'))")
    b.script("g('filter').value='running estimates';g('filter').dispatchEvent(new Event('input'))")
    b.wait("!document.querySelector('.paperCard') && document.querySelectorAll('.figures .assetCard').length===1")
    b.script("g('filter').value='';g('filter').dispatchEvent(new Event('input'))")
    b.wait("document.querySelectorAll('.paperCard').length===2")
    for w in (1000,785,720,585,390,355,320):
        b.size(w,828)
        bad=b.script("""return ['workspace','bar','rail','content','projectSpace'].filter(id=>g(id).scrollWidth>g(id).clientWidth+1)""")
        assert not bad,(w,bad)
        assert b.script("""return [...document.querySelectorAll('.paperCard,.paperActions,.projectIntro')].every(n=>n.scrollWidth<=n.clientWidth+1)"""),w
        if w in (390,320):
            b.shot("02-project-"+str(w))
    b.size(1400,926)
    b.script("g('appearance').click()")
    b.shot("02-project-dark")
    b.script("g('appearance').click();g('backProjects').click()")
    b.wait("!g('shelfPage').hidden && g('items').childElementCount===1")
    doc=tmp/"稀疏观测中的图学习"
    doc.mkdir()
    second=doc/"systems.pdf"
    second.write_bytes(paged_pdf(["Intro","Results","Discussion","End"],graphic="Intro"))
    two=cli("add",second,"--name","Graph Learning for Sparse Observations")
    (doc/"revision.tex").write_text(r"\documentclass{article}")
    cli("add",doc/"revision.tex","--name","不确定性分析 · 补充材料")
    translation=doc/"translation"
    translation.mkdir()
    (translation/"note.pdf").write_bytes((folder/"build/experiment.pdf").read_bytes())
    (translation/"note.tex").write_text(r"\documentclass{article}")
    translated=cli("add",translation/"note.tex","--name","长期观测数据的季节变化与区域差异")
    assert translated["project_id"]==two["project_id"]
    b.wait("g('items').childElementCount===2 && g('items').textContent.includes('3 篇文稿')")
    b.wait("document.querySelectorAll('#items .loaded').length===2")
    assert len(cli("projects","--project"))==2
    home=b.request("/window")
    def open_paper(row):
        ident=row["id"]
        b.script("location.hash=arguments[0]",row["project_href"][1:])
        b.wait("document.querySelector('.paperCard[data-id=\\\""+ident+"\\\"] .paperName')")
        previous=set(b.request("/window/handles"))
        target=b.request("/element",{"using":"css selector","value":f'.paperCard[data-id="{ident}"] .paperName'})
        b.request("/element/"+next(iter(target.values()))+"/click",{})
        handle=next(iter(until(lambda:set(b.request("/window/handles"))-previous)))
        b.request("/window",{"handle":handle})
        b.wait("g('book')?.querySelector('canvas') && g('page').value==='1'")
        return handle
    paper_tab=open_paper(first)
    b.script("g('next').click()")
    b.wait("g('page').value==='2'")
    b.request("/window",{"handle":home})
    b.wait("g('projectSpace')?.innerText.includes('第 2 页')")
    other_tab=open_paper(two)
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
    b.script("""Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>window.copiedLink=value}});
        g('pageLink').click()""")
    b.wait("window.copiedLink")
    assert b.script("return window.copiedLink.startsWith(arguments[0]) && !/ticket|token/.test(window.copiedLink)",
                    base+first["href"][1:]+"#page=2")
    b.script("delete navigator.clipboard;delete window.copiedLink;g('toast').hidden=true;g('siblingList').click()")
    b.wait("g('modal').open && g('modalBody').textContent.includes('对照 · appendix')")
    b.script("g('modal').close()")
    for width in (320,390,761,786,940,1024):
        b.size(width,824)
        assert b.script("""return ['libraryHome','download','galleryButton','more'].every(id=>{
            const r=g(id).getBoundingClientRect();return r.left>=0&&r.width>0&&r.right<=innerWidth+.1
        }) && g('top').scrollWidth<=innerWidth+1"""),width
    b.size(1400,926)
    b.script("g('libraryHome').click()")
    b.wait("g('projectSpace')?.innerText.includes('第 2 页') && document.querySelectorAll('.paperCard').length===2")
    b.script("g('backProjects').click()")
    b.wait("!g('shelfPage').hidden && g('items').childElementCount===2")
    b.script("document.querySelector('button[data-view=list]').click()")
    b.wait("g('featured')?.innerText.includes('第 2 页')")
    b.script("g('items').querySelector('.star').click()")
    b.wait("g('items').querySelector('.star[aria-pressed=true]') && g('featured').querySelector('img')")
    b.shot("04-list")
    b.script("document.querySelector('[data-filter=starred]').click()")
    b.wait("g('items').childElementCount===1")
    b.script("document.querySelector('[data-filter=all]').click();g('filter').value='sparse';g('filter').dispatchEvent(new Event('input'))")
    b.wait("g('items').childElementCount===1 && g('items').firstChild.dataset.id==="+json.dumps(two["project_id"]))
    assert b.script("return g('items').querySelector('.paperHit').href===arguments[0] && g('items').querySelector('.quickRead').href===arguments[0]",base+two["href"][1:])
    b.script("g('items').querySelector('.more').click()")
    b.wait("!g('options').hidden")
    b.script("[...g('options').children].find(x=>x.textContent.includes('修改显示')).click()")
    b.wait("g('sheet').open")
    b.script("g('details').querySelector('input').value='稀疏观测与图学习';g('details').querySelector('button').click()")
    b.wait("g('items').textContent.includes('稀疏观测与图学习')")
    b.script("g('filter').value='';g('filter').dispatchEvent(new Event('input'));document.querySelector('button[data-view=grid]').click();g('toast').hidden=true")
    b.wait("g('items').querySelectorAll('img').length===2")
    b.shot("05-grid")
    quick_navigation(b,first,two,base)
    b.size(390,828)
    b.shot("05-grid-mobile")
    b.size(320,824)
    assert b.script("return ['heading','shelf','content','items','rail','bar'].every(id=>g(id).scrollWidth<=g(id).clientWidth+1)")
    b.size(390,828)
    b.script("g('quick').click()")
    b.wait("g('jump').open && g('jumpResults').querySelector('.jumpItem')")
    assert b.script("return g('jump').scrollWidth<=g('jump').clientWidth+1")
    b.shot("05-jump-mobile")
    b.script("g('jumpClose').click()")
    b.size(1400,926)
    updated_filter(b,second)
    b.script("[...document.querySelectorAll('.entry')].filter(n=>n.querySelector('.getPdf')).slice(0,2).forEach(n=>n.querySelector('input').click())")
    b.wait("!g('batch').hidden&&!g('batchAll').disabled")
    for control,name in (("batchAll","texview-2-figures.zip"),("batchPDF","texview-2.zip")):
        btn=b.request("/element",{"using":"css selector","value":"#"+control})
        b.request("/element/"+next(iter(btn.values()))+"/click",{})
        b.wait("g('sheet').open && g('confirmDownload') && document.querySelectorAll('.zipSection').length>=2")
        b.script("g('confirmDownload').click()")
        path=b.download_dir/name
        try:
            until(lambda: path.is_file() and zipfile.is_zipfile(path), 9)
        except AssertionError:
            found=[str(p.relative_to(tmp)) for p in tmp.rglob("*.zip")]
            raise AssertionError((name,found,b.script("return g('toast').textContent"))) from None
        print("Downloaded",name,flush=True)
        with zipfile.ZipFile(path) as download:
            paths=download.namelist()
            assert sum(x.endswith(".pdf") and "figures/" not in x for x in paths)==4,paths
            assert any("figures/" in x for x in paths)==(control=="batchAll"),paths
            assert not download.testzip()
        b.wait("!g('batchAll').disabled")
    b.script("g('batchMove').click()")
    b.wait("g('items').childElementCount===0 && g('toast').textContent.includes('撤销')")
    assert len([x for x in cli("projects") if x["archived"]])==5
    assert len([x for x in cli("projects","--project") if x["archived"]])==2
    b.script("document.querySelector('[data-filter=archived]').click()")
    b.wait("g('items').childElementCount===2 && g('headingText').innerText.includes('归档')")
    b.shot("06-archive")
    b.script("g('selectAll').click();g('batchMove').click()")
    b.wait("g('items').childElementCount===0 && g('emptyShelf').textContent.includes('归档')")
    b.script("document.querySelector('[data-filter=all]').click();g('appearance').click();g('toast').hidden=true")
    b.wait("g('items').childElementCount===2")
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
    b.script("g('libraryHome').click()")
    b.wait("document.querySelectorAll('.paperCard').length===3 && document.querySelector('[data-filter=updates]').hidden")
    b.request("/url",{"url":base+first["href"][1:]})
    b.wait("g('book')?.querySelector('canvas') && g('page').value==='2'")
    b.script("g('more').click()")
    b.wait("g('modalBody').querySelector('.command-item') && g('modalBody').textContent.includes('对照 · appendix')")
    b.script("[...document.querySelectorAll('.command-item')].find(n=>n.textContent.includes('对照 · appendix')).click()")
    b.wait("g('parallel')?.open && !g('pairLock').disabled && document.querySelector('.sidePage')?.value==='2' && !location.hash.includes('compare=')")
    b.script("g('pairClose').click()")
    b.request("/url",{"url":base+first["href"][1:]})
    b.wait("g('book')?.querySelector('canvas') && g('page').value==='2'")
    cli("remove",first["id"])
    b.wait("g('empty').textContent.includes('暂时不可用')")
    assert b.script("return !g('book').querySelector('canvas') && !g('libraryHome').hidden")
    print("Verified hot registration, authentication, two documents, reading position, gallery, bulk ZIP, archive/restore, rename, dark theme and mobile layouts.",flush=True)


def run(captures, browser_type=Firefox, scenario=test):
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
                    scenario(b,http,app,tmp)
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
