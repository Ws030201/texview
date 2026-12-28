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
                b.request("/url",{"url":data["url"]+"&lang=en"})
                b.wait("document.querySelectorAll('#items .loaded').length===3 && !location.search")
                if b.script("return document.documentElement.dataset.theme==='dark'"):
                    b.script("g('appearance').click()")
                assert b.script("return g('headingText').textContent==='All projects'")
                b.shot("demo-library")
                b.script("g('addPaper').click()")
                b.wait("g('sheet').open && g('details').querySelector('textarea').value.startsWith('Use texview')")
                b.shot("demo-add")
                b.script("g('cancel').click()")
                for width in (320,390,768,960):
                    b.size(width,812)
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
                b.script("document.querySelector('.openPair').click()")
                b.wait("g('parallel').open && document.querySelectorAll('.pairReader canvas').length>=2")
                b.shot("demo-compare")
                b.script("g('pairClose').click();location.href=document.querySelector('.paperCard .openPaper').href")
                b.wait("g('book')?.querySelector('canvas') && g('page').value==='1'")
                assert b.script("return performance.getEntriesByType('resource').every(e=>e.name.startsWith(location.origin+'/')||e.name.startsWith('blob:'))")
                b.shot("demo-reader")
                assert b.script("return g('source').textContent.includes('source') && g('find').title.includes('Find')")
                b.size(390,844)
                b.wait("['body','width'].includes(g('zoom').value) && g('book').querySelector('canvas')")
                b.shot("demo-reader-mobile")
                b.script("g('zoom').value='1.25';g('zoom').dispatchEvent(new Event('change'))")
                b.size(910,750)
                b.wait("g('zoom').value==='1.25' && g('page').value==='1'")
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
