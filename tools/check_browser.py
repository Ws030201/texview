#!/usr/bin/env python3
"""Optional end-to-end checks with Firefox or Chrome and the Python standard library."""
import argparse
import base64
import io
import zipfile
import contextlib
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import texview as tv


def until(fn, timeout=18):
    start = time.monotonic()
    while time.monotonic()-start < timeout:
        if result := fn():
            return result
        time.sleep(.08)
    raise AssertionError("Browser condition timed out")


class WebDriver:
    def __init__(self, path, captures):
        self.tmp, self.captures = path, captures
        self.session = ""
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]

    def request(self, path, value=None, method=None):
        http = HTTPConnection("127.0.0.1", self.port, timeout=35)
        try:
            http.request(method or ("POST" if value is not None else "GET"),
                         self.session+path, json.dumps(value) if value is not None else None,
                         {"Content-Type":"application/json"})
            response = http.getresponse()
            data = json.loads(response.read())["value"]
            if response.status >= 400:
                raise RuntimeError((path, data.get("message", "webdriver failure")[:400]))
            return data
        finally:
            http.close()

    def script(self, script, *args):
        return self.request("/execute/sync",{"script":"const g=id=>document.getElementById(id);"+script,"args":args})

    def wait(self, expression, timeout=18):
        try:
            until(lambda:self.script("return !!("+expression+")"), timeout)
        except AssertionError:
            raise AssertionError((expression,self.script("return document.body.innerText.slice(0,750)"))) from None

    def size(self,w,h):
        rect=self.request("/window/rect", {"width":w, "height":h})
        diff=self.script("return [outerWidth-innerWidth,outerHeight-innerHeight]")
        if any(diff):
            self.request("/window/rect", {"width":w+diff[0],"height":h+diff[1]})
        time.sleep(.35)
        return self.script("return [innerWidth,innerHeight]")

    def shot(self,name):
        time.sleep(.35)
        if self.captures:
            self.captures.mkdir(exist_ok=True,parents=True)
            (self.captures/(name+".png")).write_bytes(base64.b64decode(self.request("/screenshot")))
        print(name, self.script("return [innerWidth,innerHeight,g('page')?.value,g('zoom')?.value]"), flush=True)


class Firefox(WebDriver):
    @contextlib.contextmanager
    def running(self):
        # A fresh profile and a non-routable proxy keep the test independent of the user's browser.
        bundle=Path("/snap/firefox/current/usr/lib/firefox")
        def binary(name):
            return os.getenv(name.upper()) or str(bundle/name if (bundle/name).is_file() else shutil.which(name) or name)
        env = {**os.environ,"HOME":str(self.tmp),"TMPDIR":str(self.tmp),"MOZ_HEADLESS":"1",
               "GSETTINGS_BACKEND":"memory","MOZ_CRASHREPORTER_DISABLE":"1"}
        proc = subprocess.Popen([binary("geckodriver"),"--host","127.0.0.1","--port",str(self.port),"--log","error"],
                                env=env,cwd=self.tmp,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        def ready():
            if proc.poll() is not None:
                raise RuntimeError(proc.stderr.read(2048).decode(errors="replace"))
            try:
                return self.request("/status")["ready"]
            except OSError:
                return False
        try:
            until(ready)
            prefs = {"intl.accept_languages":"zh-CN, zh","network.proxy.type":1,"network.proxy.http":"127.0.0.1","network.proxy.http_port":1,
                     "network.proxy.ssl":"127.0.0.1","network.proxy.ssl_port":1,
                     "network.proxy.no_proxies_on":"localhost, 127.0.0.1",
                     "network.dns.disablePrefetch":True,"network.prefetch-next":False,
                     "browser.shell.checkDefaultBrowser":False, "browser.region.update.enabled":False,
                     "telemetry.fog.test.localhost_port":-1,"app.update.auto":False,
                     "network.captive-portal-service.enabled":False,"network.connectivity-service.enabled":False,
                     "layout.css.devPixelsPerPx":"1.0"}
            if getattr(self,"download_dir",None):
                prefs.update({"browser.download.folderList":2,"browser.download.dir":str(self.download_dir),
                              "browser.download.useDownloadDir":True,"browser.download.alwaysOpenPanel":False,
                              "browser.helperApps.neverAsk.saveToDisk":"application/zip,application/pdf"})
            # Firefox desktop enforces a 500px minimum via its own chrome CSS.
            # Limit this override to the temporary browser chrome, never page styles.
            profile=io.BytesIO()
            with zipfile.ZipFile(profile, "w") as archive:
                archive.writestr("chrome/userChrome.css", ":root { min-width:0!important; }")
            prefs["toolkit.legacyUserProfileCustomizations.stylesheets"]=True
            opts={"binary":binary("firefox"), "args":["-headless"], "prefs":prefs,
                  "profile":base64.b64encode(profile.getvalue()).decode()}
            result=self.request("/session",{"capabilities":{"alwaysMatch":{"moz:firefoxOptions":opts}}})
            self.session="/session/"+result["sessionId"]
            yield self
        finally:
            if self.session:
                with contextlib.suppress(Exception):
                    self.request("", method="DELETE")
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            proc.stderr.close()


class Chromium(WebDriver):
    """Reuse the W3C client. Use real browser input events via the DevTools driver."""
    @contextlib.contextmanager
    def running(self):
        env = {**os.environ,"HOME":str(self.tmp),"TMPDIR":str(self.tmp),
               "XDG_CACHE_HOME":str(self.tmp/"cache"),"XDG_CONFIG_HOME":str(self.tmp/"config")}
        driver=os.environ.get("CHROMEDRIVER","chromedriver")
        chrome=os.environ.get("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium")
        if not chrome:
            raise RuntimeError("Set CHROME_BIN to the Chrome or Chromium executable")
        flags=["--lang=zh-CN","--headless","--remote-debugging-pipe","--disable-dev-shm-usage","--no-first-run",
               "--no-default-browser-check","--disable-background-networking","--disable-component-update",
               "--disable-extensions","--disable-sync","--metrics-recording-only",
               "--proxy-server=http://127.0.0.1:1","--proxy-bypass-list=localhost;127.0.0.1"]
        proc=subprocess.Popen([driver,"--port="+str(self.port),"--allowed-ips=127.0.0.1"],
                              cwd=self.tmp,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        def ready():
            if proc.poll() is not None:
                raise RuntimeError(proc.stderr.read(2048).decode(errors="replace"))
            try:
                return self.request("/status")["ready"]
            except OSError:
                return False
        try:
            until(ready)
            options={"binary":chrome,"args":flags,"prefs":{"intl.accept_languages":"zh-CN,zh"}}
            if getattr(self,"download_dir",None):
                options["prefs"]={**options["prefs"],"download.default_directory":str(self.download_dir),
                                  "download.prompt_for_download":False,
                                  "profile.default_content_setting_values.automatic_downloads":1}
            result=self.request("/session",{"capabilities":{"alwaysMatch":{"goog:chromeOptions":options}}})
            self.session="/session/"+result["sessionId"]
            yield self
        finally:
            if self.session:
                with contextlib.suppress(Exception):
                    self.request("",method="DELETE")
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            proc.stderr.close()

    def devtools(self, command, **params):
        return self.request("/goog/cdp/execute",{"cmd":command,"params":params})

    def size(self,w,h):
        self.devtools("Emulation.setDeviceMetricsOverride",width=w,height=h,mobile=w<=760,deviceScaleFactor=1)
        self.devtools("Emulation.setTouchEmulationEnabled",enabled=w<=760,maxTouchPoints=5)
        time.sleep(.35)
        return self.script("return [innerWidth,innerHeight]")

    def touch(self):
        def fire(kind,*points):
            self.devtools("Input.dispatchTouchEvent",type=kind,
                          touchPoints=[{"x":x,"y":y,"id":i} for i,(x,y) in enumerate(points)])
        self.script("g('zoom').value='width';g('zoom').dispatchEvent(new Event('change'))")
        for _ in range(2):
            fire("touchStart",(54,308))
            fire("touchEnd")
        self.wait("g('zoom').value==='1.25'")
        fire("touchStart",(50,206),(250,206))
        fire("touchMove",(50,206),(210,206))
        fire("touchEnd")
        self.wait("Number(g('zoom').value)===1&&!g('book').classList.contains('pinching')&&g('page').value==='2'")
        print("Verified DevTools touch double tap and pinch", flush=True)


def simulate_touch(b):
    # These are application event checks. Native touch physics and browser
    # gestures still need a real phone for verification.
    b.script("""
        g('zoom').value='width';g('zoom').dispatchEvent(new Event('change'));
        const finger=(x,y)=>({clientX:x,clientY:y});
        window.testTouch=(type,touches,changed=touches)=>{
          const event=new Event(type,{bubbles:true,cancelable:true});
          Object.defineProperties(event,{touches:{value:touches},changedTouches:{value:changed}});
          g('book').dispatchEvent(event);
        };
        const point=[finger(100,100)];
        for(let i=0;i<2;i++){testTouch('touchstart',point);testTouch('touchend',[],point)}
    """)
    b.wait("g('zoom').value==='1.25'")
    b.script("""
        const a={clientX:50,clientY:100},b={clientX:250,clientY:100},c={clientX:210,clientY:100};
        testTouch('touchstart',[a,b]);testTouch('touchmove',[a,c]);testTouch('touchend',[],[a,c]);
    """)
    b.wait("Number(g('zoom').value)===1&&!g('book').classList.contains('pinching')&&g('page').value==='2'")


def exercise(b, app, root, origin, http):
    b.size(1440,940)
    b.request("/url",{"url":origin+"/?"+urlencode({"token":app.auth.token})})
    b.wait("g('book').querySelector('canvas') && g('total').textContent.includes('3')")
    assert not b.script("return location.search")
    b.shot("reader")
    b.script("g('next').click();g('zoom').value='1.25';g('zoom').dispatchEvent(new Event('change'))")
    b.wait("g('page').value==='2'&&g('zoom').value==='1.25'")
    b.request("/refresh",{})
    b.wait("g('book').querySelector('canvas') && g('page').value==='2' && g('zoom').value==='1.25'")
    b.script("g('focus').click()")
    b.wait("document.body.classList.contains('concentrate')")
    b.script("g('exitFocus').click();g('more').click()")
    b.wait("g('modal').open&&document.querySelector('.command-item')")
    b.script("g('modalClose').click()")
    http.interrupt_poll=True
    b.wait("g('live').classList.contains('error')&&g('book').querySelector('canvas')")
    b.wait("g('live').classList.contains('online')&&g('page').value==='2'&&g('zoom').value==='1.25'")
    print("Verified reader preserved across a transient outage",flush=True)
    for width in (1152,980,768,390,360,320):
        actual=b.size(width,844)
        print("viewport",width,actual, flush=True)
        assert actual==[width,844],actual
        assert b.script("return g('top').scrollWidth<=innerWidth+1 && document.querySelector('.toolbar').scrollWidth<=innerWidth+1"),actual
    b.size(390,844)
    if isinstance(b,Chromium):
        b.touch()
    else:
        simulate_touch(b)
    b.script("g('zoom').value='width';g('zoom').dispatchEvent(new Event('change'));g('find').click();g('query').value='observations';g('query').dispatchEvent(new Event('input'))")
    b.wait("document.querySelector('mark.current')&&document.querySelector('#hits .hit mark')")
    assert not b.script("return g('diagnostics').classList.contains('bad')")
    b.shot("mobile")
    b.script("g('findClose').click();g('projects').value='chinese';g('projects').dispatchEvent(new Event('change'));g('theme').click()")
    b.wait("g('book').querySelector('canvas') && g('total').textContent.includes('2') && document.body.innerText.includes('main.tex')",30)
    b.shot("chinese")
    b.size(1440,940)
    b.script("g('projects').value='minimal';g('projects').dispatchEvent(new Event('change'));g('theme').click()")
    b.wait("g('book').querySelector('canvas')&&g('total').textContent.includes('3')&&g('confirmVersion')")
    b.script("document.querySelector('[data-tab=thumbs]').click()")
    b.wait("document.querySelector('#outline .chapter-link[data-no=\\\"2\\\"]')")
    b.script("g('prev').click();document.querySelector('.chapter-link').click()")
    b.wait("g('page').value==='2'")
    b.script("document.querySelectorAll('#navTabs button')[1].click()")
    b.wait("document.querySelector('#thumbPages button[aria-current=true] canvas')")
    b.script("document.querySelectorAll('#navTabs button')[2].click();document.querySelector('.bookmark-toggle').click()")
    b.wait("document.querySelector('.bookmark-row').textContent.includes('第 2 页')")
    b.script("g('zoom').value='1.25';g('zoom').dispatchEvent(new Event('change'));g('compare').click()")
    b.wait("g('page').value==='2'&&!g('confirmVersion').disabled&&document.querySelector('.revision')")
    b.script("g('confirmVersion').click()")
    b.wait("g('confirmVersion').disabled")
    paper=root/"minimal"
    main=paper/"main.tex"
    chapter=paper/"observations.tex"
    original=main.read_text()
    observations=chapter.read_text()

    def edit(file, body, count, changes):
        started=time.monotonic()
        file.write_text(body)
        b.wait("document.querySelectorAll('.revision').length==="+str(count)+
               "&&g('changeCount').textContent==='"+str(changes)+"'&&!g('reviewProgress')&&!g('confirmVersion').disabled",30)
        assert b.script("return g('zoom').value==='1.25' && g('page').value==='2'")
        print("updated",count,changes,"changed pages in",round(time.monotonic()-started,2),"s",flush=True)

    edit(chapter,observations+"The final sample is within two percent of the reference.\n",2,1)
    b.wait("g('toast').textContent.includes('第 2 页')")
    edit(main,original.replace("a large measurement error","a systematic calibration error"),3,2)
    edit(main,main.read_text().replace("systematic bias.","systematic bias across trials."),4,3)
    b.script("document.querySelector('.change-row input').click();document.querySelector('[aria-label^=写意见]').click()")
    b.wait("document.querySelector('textarea.opinion')")
    b.script("document.querySelector('.opinion').value='请核对表述与实验设置。';document.querySelector('.note-controls .primary').click()")
    b.wait("document.querySelector('.page-note')")
    b.request("/refresh",{})
    b.wait("g('book').querySelector('canvas')&&g('changeCount').textContent==='3'&&document.querySelector('.page-note')")
    b.script("document.querySelector('[data-tab=thumbs]').click()")
    b.wait("document.querySelector('.bookmark-row').textContent.includes('第 2 页')")
    b.script("g('compare').click()")
    assert b.script("return g('page').value==='2'&&g('zoom').value==='1.25'&&document.querySelector('.change-row input').checked")
    b.script("g('reviewPair').click()")
    b.wait("g('pixels') && g('leftbook').querySelector('canvas')&& g('sidebook').querySelector('canvas')")
    b.script("g('pixels').click();document.dispatchEvent(new KeyboardEvent('keydown',{key:'j'}))")
    b.wait("document.querySelector('#sidebook [data-page=\"2\"] .overlay') && g('page').value==='2'")
    b.script("g('toast').hidden=true")
    b.shot("versions")
    b.size(390,844)
    b.wait("getComputedStyle(g('flip')).display!=='none' && g('stage').dataset.side==='right'")
    b.script("g('flip').click()")
    b.wait("getComputedStyle(g('sidebook')).visibility==='hidden'&&g('page').value==='2'")
    b.script("g('flip').click()")
    b.size(1440,940)
    b.script("g('modebar').querySelector('[aria-label=返回当前版本]').click()")
    b.wait("!g('book').hidden&&g('page').value==='2'&&g('zoom').value==='1.25'")
    b.script("const m=document.querySelector('.baseline');m.value='prior';m.dispatchEvent(new Event('change'))")
    b.wait("g('changeCount').textContent==='1'&&document.querySelector('.change-row').textContent.includes('3')")
    b.script("g('reviewPair').click()")
    b.wait("g('pixels')&&g('page').value==='3'")
    frozen=b.script("return g('modebar').querySelector('b').title")
    chapter.write_text(observations+"The instrument was calibrated before each run.\n")
    b.wait("!g('changeNotice').hidden&&g('changeNotice').textContent.includes('新版')",30)
    assert frozen==b.script("return g('modebar').querySelector('b').title")
    b.script("g('changeNotice').querySelector('button').click()")
    b.wait("g('modebar').hidden&&document.querySelectorAll('.revision').length===5&&g('changeCount').textContent==='1'&&document.querySelector('.change-row').textContent.includes('2')")
    b.script("document.querySelectorAll('.version-actions button')[1].click()")
    b.wait("document.querySelectorAll('.version-select input').length===2")
    b.script("""const s=document.querySelectorAll('.version-select select');
                s[0].selectedIndex=s[0].options.length-1;s[1].selectedIndex=1;
                document.querySelector('#modalBody form').requestSubmit()""")
    b.wait("document.querySelector('.diff-row')")
    b.script("g('toast').hidden=true")
    b.shot("diff")
    b.script("g('modebar').querySelector('[aria-label=返回阅读]').click();document.querySelector('[data-tab=files]').click()")
    chapter.write_text(observations+"\\TexviewDeliberateError\n")
    b.wait("g('lastBuild').textContent.includes('失败')",30)
    b.script("g('diagnostics').click()")
    b.wait("document.querySelector('.issue .error')&&document.querySelector('.issue').innerText.includes('observations.tex:3')")
    b.script("document.querySelector('.issue').click()")
    b.wait("document.querySelector('.line.focus[data-line=\"3\"]')")
    assert b.script("return g('diagnostics').classList.contains('bad')")
    b.shot("diagnostics")
    b.script("""Object.defineProperty(navigator,"clipboard",{configurable:true,value:{writeText:async value=>{window.reviewCopy=value}}});
                document.querySelector('.issue-line [aria-label=加入审阅清单]').click();g('compare').click()""")
    b.wait("!g('copyList').disabled&&document.querySelector('.change-row input')")
    b.script("document.querySelector('.change-row input').click();g('copyList').click()")
    b.wait("window.reviewCopy?.includes('observations.tex:3')&&window.reviewCopy.includes('第 2 页')&&window.reviewCopy.includes('审阅版')")
    b.script("g('copyLocation').click()")
    b.wait("window.reviewCopy==='observations.tex:3'")
    b.script("g('sourceLine').focus();g('sourceLine').value='2';g('sourceLine').blur();g('wrapLines').click()")
    b.wait("document.querySelector('.line.focus[data-line=\\\"2\\\"]')&&g('preview').classList.contains('wrap')")
    b.size(320,800)
    assert b.script("return document.querySelector('.toolbar').scrollWidth<=innerWidth+1")
    b.script("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))")
    b.wait("!g('book').hidden&&!g('top').classList.contains('text-mode')")
    b.size(1440,940)
    assert not b.script("return performance.getEntriesByType('resource').some(x=>/^https?:/.test(x.name)&&!x.name.startsWith(location.origin+'/'))")


def check_external(b, tmp, http):
    """All input and derived files live in the test's temporary directory."""
    raw=tmp/"external"
    raw.mkdir()
    output=raw/"review.pdf"
    pdfs=sorted((tmp/"minimal"/".texview"/"history").glob("*.pdf"))
    assert len(pdfs)>=5
    origin="http://127.0.0.1:"+str(http.server_port)
    def setup(*extra):
        args=tv.options(["serve",str(raw),"--bind","127.0.0.1","--port","0","--pdf-only",*extra])
        service=tv.App(args)
        http.app=service
        service.start()
        b.request("/url",{"url":origin+"/?"+urlencode({"token":service.auth.token})})
        b.wait("g('book').querySelector('canvas')&&g('confirmVersion')&&g('projects').value==='external'")
        b.script("g('compare').click()")
        return service
    shutil.copyfile(pdfs[0],output)
    with contextlib.closing(setup()) as service:
        b.script("g('confirmVersion').click()")
        b.wait("g('confirmVersion').disabled")
        shutil.copyfile(pdfs[1],output)
        b.wait("g('changeCount').textContent==='1'")
        b.script("document.querySelector('.change-row input').click()")
        b.wait("!g('copyList').disabled")
        b.request("/refresh",{})
        b.wait("g('review').textContent.includes('旧 PDF 无快照')")
        b.script("g('compare').click();document.querySelector('#review .review-actions button:last-child').click()")
        b.wait("g('modalBody').textContent.includes('第 2 页')")
        assert not (raw/".texview").exists()
        b.script("g('modalClose').click()")
    with contextlib.closing(setup("--track-pdf")) as service:
        b.wait("document.querySelectorAll('.revision').length===1")
        b.script("g('confirmVersion').click();g('next').click()")
        b.wait("g('confirmVersion').disabled&&g('page').value==='2'")
        output.write_bytes(b"%PDF-")
        b.wait("!g('changeNotice').hidden")
        assert b.script("return g('page').value==='2'&&!g('book').hidden")
        shutil.copyfile(pdfs[2],output)
        b.wait("document.querySelectorAll('.revision').length===2&&g('changeCount').textContent==='1'&&g('page').value==='2'")
    with contextlib.closing(setup()) as service:
        b.wait("g('changeCount').textContent==='1'&&!g('reviewPair').disabled")
        b.script("g('reviewPair').click()")
        b.wait("g('pixels')&&g('leftbook').querySelector('canvas')&&g('sidebook').querySelector('canvas')")
        assert b.script("return g('diagnostics').hidden && g('source').hidden")
    print("Verified read-only recovery, external tracking and restart",flush=True)


def paged_pdf(sections,graphic=None):
    # A local synthetic PDF, large enough to require PDF.js range requests.
    # A visible folio changes after insertion. Section content is otherwise stable.
    items=[b"<< /Type /Catalog /Pages 2 0 R >>",b"",b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    refs=[]
    for n,title in enumerate(sections,1):
        page=len(items)+1
        refs.append(f"{page} 0 R")
        content=(f"BT /F 18 Tf 70 556 Td (Section {title}) Tj ET\n"
                 f"BT /F 10 Tf 298 43 Td ({n}) Tj ET\n"
                 + ("0.2 0.5 0.3 rg 70 320 180 60 re f\n" if graphic==title else "")).encode("ascii")
        items.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources "
                      f"<< /Font << /F 3 0 R >> >> /Contents {page+1} 0 R >>").encode())
        items.append(f"<< /Length {len(content)} >>\nstream\n".encode()+content+b"endstream")
    items[1]=f"<< /Type /Pages /Kids [{' '.join(refs)}] /Count {len(refs)} >>".encode()
    body=bytearray(b"%PDF-1.4\n"+(b"%"+b"A"*72+b"\n")*5300)
    xref=["0000000000 65535 f "]
    for i,content in enumerate(items,1):
        xref.append(f"{len(body):010d} 00000 n ")
        body.extend(f"{i} 0 obj\n".encode()+content+b"\nendobj\n")
    x=len(body)
    trailer=(f"xref\n0 {len(xref)}\n"+"\n".join(xref)+f"\ntrailer\n<< /Size {len(xref)} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n")
    return body+trailer.encode()


def check_alignment(b, tmp, http):
    # On a phone the reader displays one side at a time, without a desktop gap.
    b.size(1440,940)
    paper=tmp/"A long project title · 编译版本与审阅记录"
    paper.mkdir()
    pdf=paper/"A long PDF title with spaces and unicode 英文论文.pdf"
    pdf.write_bytes(paged_pdf("ABCDE"))
    args=tv.options(["serve",str(paper),"--bind","127.0.0.1","--port","0","--track-pdf"])
    with contextlib.closing(tv.App(args)) as service:
        http.app=service
        service.start()
        origin="http://127.0.0.1:"+str(http.server_port)
        b.request("/url",{"url":origin+"/?"+urlencode({"token":service.auth.token})})
        b.wait("g('book').querySelector('canvas')&&g('confirmVersion')&&g('total').textContent.includes('5')")
        b.script("g('compare').click();g('confirmVersion').click()")
        b.wait("g('confirmVersion').disabled")
        pdf.write_bytes(paged_pdf("AXBCDE","C"))
        b.wait("g('changeCount').textContent==='2'&&g('total').textContent.includes('6')",30)
        assert b.script("return Array.from(document.querySelectorAll('.change-row')).map(r=>r.dataset.key)")==["0/2","3/4"]
        b.script("g('reviewPair').click()")
        b.wait("g('pixels')&&g('page').value==='2'&&!document.querySelector('.missing-side').hidden")
        b.script("document.dispatchEvent(new KeyboardEvent('keydown',{key:'j'}));g('pixels').click()")
        b.wait("g('page').value==='4'&&document.querySelector('#leftbook [data-page=\"3\"] .overlay')")
        b.script("g('modebar').querySelector('[aria-label=返回当前版本]').click()")
        pdf.write_bytes(paged_pdf("ACDE"))
        b.wait("g('changeCount').textContent==='1'&&document.querySelector('.change-row')?.dataset.key==='2/0'",30)
        b.script("g('reviewPair').click()")
        b.wait("g('pixels')&&g('page').value==='2'&&document.querySelector('.missing-side').textContent.includes('删除')")
        b.script("g('modebar').querySelector('[aria-label=返回当前版本]').click()")
        b.wait("g('book').querySelector('canvas')&&document.querySelectorAll('.revision').length===3")
        b.script("""const checks=document.querySelectorAll('.revision input');
                    if(checks[1].checked)checks[1].click();
                    if(!document.querySelectorAll('.revision input')[0].checked)document.querySelectorAll('.revision input')[0].click();
                    if(!document.querySelectorAll('.revision input')[2].checked)document.querySelectorAll('.revision input')[2].click();
                    document.querySelector('.version-actions button').click()""")
        b.wait("g('pixels')&&document.querySelector('.baseline').value==='custom'&&g('page').value==='2'")
        b.size(320,800)
        assert b.script("return g('top').scrollWidth<=innerWidth+1&&g('modebar').scrollWidth<=innerWidth+1")
        assert any(x and not x.startswith("bytes=0-") for x in http.range_requests)
        assert not b.script("return performance.getEntriesByType('resource').some(x=>/^https?:/.test(x.name)&&!x.name.startsWith(location.origin+'/'))")
    print("Verified Range, insertion, removal, image-only changes and selected history",flush=True)


def example_paper(path):
    """Reproduce a project's own build in a temporary directory, without texview."""
    path.mkdir()
    assets=path/"assets"
    assets.mkdir()
    out=path/"build"
    out.mkdir()
    def compile_tex(target,text):
        tex=target.with_suffix(".tex")
        tex.write_text(text)
        result=subprocess.run(["pdflatex","-no-shell-escape","-interaction=nonstopmode","-halt-on-error",
                               "-output-directory="+str(target.parent),str(tex)],
                              cwd=tex.parent,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=30)
        if result.returncode:
            raise RuntimeError(result.stdout.decode(errors="replace")[-1200:])
    # Test charts use the PDF drawing operators to avoid a plotting tool dependency.
    def chart(filename,style):
        draw=["0.89 0.90 0.88 RG 0.7 w"]
        for y in range(30,176,35):
            draw.append(f"36 {y} m 362 {y} l S")
        draw.extend(["0.38 0.41 0.39 RG 0.8 w 36 176 m 36 30 l 362 30 l S"])
        colors=["0.12 0.42 0.35","0.80 0.52 0.23"]
        for series,heights in enumerate([[30,41,59,55,82,93,102,129,135],[22,38,34,50,64,70,66,88,99]]):
            draw.append(colors[series]+" rg "+colors[series]+" RG 2.5 w")
            for n,h in enumerate(heights):
                x=53+n*36
                if style=="line":
                    draw.append(f"{x} {h+30} "+("l" if n else "m"))
                elif style=="dots":
                    draw.append(f"{x} {h+30} 5 5 re f {x-6} {h+25} 3 3 re f {x+7} {h+20} 4 4 re f")
                else:
                    draw.append(f"{x+series*12-11} 30 10 {h} re f")
            if style=="line":
                draw.append("S")
        commands="q "+" ".join(draw)+" Q"
        compile_tex(assets/filename,r"""\documentclass{article}
\usepackage[paperwidth=390bp,paperheight=210bp,margin=0bp]{geometry}
\pagestyle{empty}
\begin{document}
\noindent\pdfliteral page{"""+commands+r"""}
\hspace{45bp}\small\textsf{Trial A \qquad Trial B \hspace{122bp} Samples}\par
\end{document}""")
    chart("signal","line")
    chart("observations","dots")
    chart("means","bar")
    if shutil.which("pdftoppm"):
        subprocess.run(["pdftoppm","-singlefile","-scale-to","960","-png","means.pdf","means"],
                       cwd=assets,timeout=20,check=True)
    else:
        (assets/"means.png").write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="))
    source=r"""\documentclass[11pt]{article}
\usepackage[margin=1in]{geometry}
\usepackage{graphicx}
\graphicspath{{assets/}}
\pdfinfo{/Title (Notes on a Small Experiment)}
\title{Notes on a Small Experiment}
\author{A. Researcher}
\date{}
\begin{document}
\maketitle
\begin{abstract}
We compare two estimates of the mean of a noisy signal. The analysis follows
the measurements across nine batches, from the first observation to the
final sample mean.
\end{abstract}
\section{Motivation}
A small experiment can reveal a large measurement error. In each trial
we record a scalar observation $x_i$ and form the running mean
\[
  \overline{x}_n = \frac{1}{n}\sum_{i=1}^{n} x_i .
\]
Our aim is to see how quickly this estimate stabilizes as the sample grows.
See \pdfstartlink attr{/Border [0 0 0]} goto name {measurements}Section 2\pdfendlink.
\pdfstartlink attr{/Border [0 0 0]} user{/Subtype /Link /A << /S /URI /URI (https://example.invalid/) >>}Data\pdfendlink.
\begin{figure}[h]
\centering\includegraphics[width=.8\linewidth]{signal}
\caption{Running estimates across nine sample batches.}\label{fig:signal}
\end{figure}
\clearpage
\pdfdest name {measurements} xyz
\section{Observations}
We record the observations at equal time intervals.
\input{visuals}
\twocolumn
\section{Discussion}
The last sample has the smallest error in both trials.
The running average stabilizes after six batches, but the two estimates remain
far enough apart to be distinguished at the scale of the plot.

The first few measurements are sensitive to the starting point. We repeat
the experiment with a new starting value to check whether this effect lasts.
The mean changes little after the sixth batch.
\subsection{Sampling intervals}
A comparison at equal sample counts does not necessarily give the same
ordering as a comparison at equal times. A short interval can lower the
apparent variability by making consecutive readings more alike.

Let $n$ be the number of observations and let $\mu$ denote the reference
value. We compute the absolute error
\[
   e_n = \left|\overline{x}_n-\mu\right|
\]
for each batch in a trial. The final two errors are listed in Table 1.
\newpage
\section{Conclusion}
Repeated measurements help reveal the variability of each estimator.
The final absolute error is smaller in the first trial.

Reporting the number of observations alongside the sampling schedule
makes these results easier to interpret. The next experiment will use
an independent set of sensors and a longer observation window.
\subsection{Limitations}
The measurements come from a single instrument. A calibration shift could
affect every batch in a similar way. The current results alone do not
establish which trial would be more accurate under different conditions.
\end{document}"""
    (path/"visuals.tex").write_text(r"""\begin{figure}[h]
\centering\includegraphics[width=.6\linewidth]{means.png}
\caption{Mean signal by batch and trial.}\label{fig:mean}
\end{figure}
\begin{figure}[h]
\centering\includegraphics[width=.6\linewidth]{observations.pdf}
\caption{Individual observations over time.}\label{fig:samples}
\end{figure}
\begin{table}[h]
\centering\begin{tabular}{lcc}
Trial & Samples & Error \\\hline
A & 100 & 0.02 \\
B & 100 & 0.04 \\
\end{tabular}
\caption{Final measurement error for both trials.}\label{tab:error}
\end{table}""")
    def build(text):
        (path/"paper.tex").write_text(text)
        result=subprocess.run(["pdflatex","-no-shell-escape","-interaction=nonstopmode","-halt-on-error",
                               "-output-directory=build","-jobname=experiment","paper.tex"],
                              cwd=path,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=25)
        if result.returncode:
            raise RuntimeError(result.stdout.decode(errors="replace")[-1400:])
    build(source)
    return lambda:build(source.replace("equal time intervals","regular intervals in two trials"))



def save_comment(b,text):
    b.script("g('commentText').value=arguments[0];g('commentText').dispatchEvent(new Event('input'));g('saveComment').click()",text)
    b.wait("!g('modal').open")


def check_preview(b,tmp,http):
    paper=tmp/"paper"
    rebuild=example_paper(paper)
    args=tv.options(["preview",str(paper),"--detach","--bind","127.0.0.1",
                     "--main","paper.tex","--pdf","build/experiment.pdf"])
    service=tv.App(args)
    http.app=service
    origin=tv.Control(service,http.server_port).url
    # Exercise the LAN-only QR control through a loopback transport.
    # A private advertised address is never contacted by the test browser.
    service.args.bind="192.168.10.25"
    tv.Control(service,http.server_port)
    service.start()
    try:
        b.size(1440,940)
        b.request("/url",{"url":origin+"?"+urlencode({"token":service.auth.token})})
        b.wait("g('book').querySelector('canvas') && g('galleryButton').textContent.includes('4')")
        b.wait("g('total').textContent.includes('3')&&g('mainName').textContent==='experiment.pdf'")
        assert not b.script("return location.search")
        if b.script("return document.documentElement.dataset.theme==='dark'"):
            b.script("g('theme').click()")
        if not b.script("return g('shell').classList.contains('collapsed')"):
            b.script("g('toggle').click()")
        b.wait("g('paperTitle').textContent==='Notes on a Small Experiment'")
        b.shot("paper")
        b.wait("document.querySelectorAll('#book .pdf-link').length===1")
        assert b.script("const link=document.querySelector('.pdf-link');return !link.href&&link.clientHeight<30&&link.clientWidth>8")
        b.script("document.querySelector('#book .pdf-link').click()")
        b.wait("g('page').value==='2'&&!g('jumpBack').hidden")
        b.script("g('jumpBack').click()")
        b.wait("g('page').value==='1'&&g('jumpBack').hidden")
        def direct(target):
            b.request("/url",{"url":origin+"?"+urlencode({"token":service.auth.token})+"#"+target})
            b.wait("!location.hash&&!location.search&&g('book').querySelector('canvas')&&g('confirmVersion')")
        direct("find=equal+time+intervals")
        b.wait("g('page').value==='2'&&document.querySelector('#book mark.current')&&g('matches').textContent==='1/1'")
        b.script("g('findClose').click();g('prev').click()")
        b.wait("g('page').value==='1'")
        direct("figure=fig%3Amean")
        b.wait("g('modal').open&&document.querySelector('.figure-stage img')&&g('modalBody').textContent.includes('fig:mean')")
        b.script("document.querySelector('.figure-qr').click()")
        b.wait("document.querySelector('.pair-area canvas')&&g('modalBody').textContent.includes('此图表')")
        assert len(service.auth.tickets)==1
        ticket=next(iter(service.auth.tickets))
        b.request("/url",{"url":origin+"?ticket="+ticket+"#figure=fig%3Amean"})
        b.wait("g('modal').open&&document.querySelector('.figure-stage img')&&g('confirmVersion')")
        assert not service.auth.tickets
        b.script("document.querySelector('.figure-comment').click()")
        b.wait("g('commentText')&&g('modalTitle').textContent.includes('fig:mean')")
        save_comment(b,"请给这张图补充误差棒。")
        b.wait("document.querySelector('.reading-note-link')?.innerText.includes('fig:mean')")
        b.script("document.querySelector('.reading-note-link').click()")
        b.wait("document.querySelector('.figure-stage img')")
        b.script("g('modalClose').click()")
        direct("figures")
        b.wait("g('modal').open&&!location.hash&&!location.search&&document.querySelectorAll('.figure-thumb canvas').length>=3")
        b.wait("document.querySelector('.figure-thumb .page-tag')?.textContent.includes('第 2 页')")
        b.shot("gallery")
        b.script("document.querySelector('.figure-card').click()")
        b.wait("document.querySelector('.figure-stage canvas')")
        b.script("document.querySelector('.figure-stage canvas').click()")
        b.wait("document.querySelector('.figure-stage.magnified')")
        b.script("document.querySelector('.figure-nav button:last-child').click()")
        b.wait("document.querySelector('.figure-stage img') && g('modalBody').textContent.includes('px')")
        b.script("document.querySelector('.figure-actions .primary').click()")
        b.wait("!g('modal').open&&g('page').value==='2'")
        b.script("g('pair').click()")
        b.wait("g('modal').open&&document.querySelector('.pair-area canvas')&&g('modalBody').textContent.includes('第 2 页')")
        b.script("g('modalClose').click()")
        ticket=next(iter(service.auth.tickets))
        b.script("g('prev').click()")
        b.wait("g('page').value==='1'")
        b.request("/url",{"url":origin+"?ticket="+ticket+"#page=2"})
        b.wait("g('book').querySelector('canvas')&&g('page').value==='2'&&!location.hash&&!location.search")
        assert not service.auth.tickets
        for w in (1152,1024,941,880,768,390,360,320):
            assert b.size(w,844)==[w,844]
            assert b.script("return g('top').scrollWidth<=innerWidth+1&&document.querySelector('.toolbar').scrollWidth<=innerWidth+1"),w
        b.size(390,844)
        b.script("g('zoom').value='width';g('zoom').dispatchEvent(new Event('change'))")
        b.wait("g('page').value==='2'&&g('book').querySelector('[data-page=\"2\"] canvas')")
        b.script("g('zoom').value='body';g('zoom').dispatchEvent(new Event('change'))")
        b.wait("g('book').scrollLeft>35&&g('book').querySelector('[data-page=\"2\"] canvas')")
        b.shot("paper-mobile")
        b.script("g('zoom').value='column';g('zoom').dispatchEvent(new Event('change'))")
        b.wait("!g('flipColumn').hidden&&g('flipColumn').textContent==='左栏'")
        start_left=b.script("return g('book').scrollLeft")
        b.script("g('next').click()")
        b.wait("g('page').value==='2'&&g('flipColumn').textContent==='右栏'")
        assert b.script("return g('book').scrollLeft")>start_left+230
        b.script("g('next').click()")
        b.wait("g('page').value==='3'&&g('flipColumn').textContent==='左栏'&&g('book').innerText.includes('Discussion')")
        b.shot("column-mobile")
        b.wait("document.querySelector('#book [data-page=\"3\"] .textLayer')")
        assert b.script("""const match=[...document.querySelectorAll('#book .textLayer span')].find(el=>el.textContent==='Conclusion');
            return match&&match.getBoundingClientRect().left>=innerWidth""")
        b.script("g('flipColumn').click()")
        b.wait("g('page').value==='3'&&g('flipColumn').textContent==='右栏'&&g('next').disabled")
        b.script("g('flipColumn').click()")
        direct("find=Repeated+measurements")
        b.wait("g('page').value==='3'&&g('flipColumn').textContent==='右栏'&&document.querySelector('#book mark.current')")
        b.wait("""(()=>{const rect=document.querySelector('#book mark.current')?.getBoundingClientRect();
            return rect&&rect.left>=0&&rect.right<=innerWidth+2&&rect.top>90&&rect.bottom<innerHeight-64&&g('hits').hidden})()""")
        direct("page=3&column=right&offset=100")
        b.wait("g('page').value==='3'&&g('zoom').value==='column'&&g('flipColumn').textContent==='右栏'")
        b.script("g('prev').click();g('prev').click()")
        b.wait("g('page').value==='2'&&g('flipColumn').textContent==='右栏'")
        b.script("g('zoom').value='body';g('zoom').dispatchEvent(new Event('change'))")
        b.wait("g('book').innerText.includes('equal time')")
        assert b.script("return document.querySelectorAll('.reading-note').length===1")
        b.script("""const line=[...document.querySelectorAll('#book .textLayer span')].find(s=>s.textContent.includes('equal time'));
            const r=document.createRange();r.selectNodeContents(line);getSelection().removeAllRanges();getSelection().addRange(r)""")
        b.wait("!g('selectionNote').hidden")
        b.script("g('selectionNote').click()")
        b.wait("g('commentText')&&document.querySelector('.remark-body blockquote')?.textContent.includes('equal time')")
        assert b.script("return !document.querySelector('.quote-option input').checked&&g('saveComment').disabled")
        b.script("g('commentText').value='请说明两次采样之间的间隔，单位用秒。';g('commentText').dispatchEvent(new Event('input'))")
        b.shot("note-mobile")
        b.script("g('saveComment').click()")
        b.wait("!g('modal').open&&document.querySelectorAll('.reading-note').length===2&&g('quickNote').textContent.includes('2')")
        b.script("g('compare').click();document.querySelector('.reading-note .square').click()")
        b.wait("g('commentText')&&!document.querySelector('.quote-option')&&g('commentText').value.includes('间隔')")
        b.script("g('modalClose').click();g('shade').click()")
        b.script("""const line=[...document.querySelectorAll('#book .textLayer span')].find(s=>s.textContent.includes('Observations'));
            const r=document.createRange();r.selectNodeContents(line);getSelection().removeAllRanges();getSelection().addRange(r)""")
        b.wait("!g('selectionNote').hidden")
        b.script("g('selectionNote').click();document.querySelector('.quote-option input').click()")
        save_comment(b,"节标题可以更具体。")
        direct("page=2")
        b.wait("document.querySelectorAll('.reading-note-link').length===3")
        b.script("""[...document.querySelectorAll('.reading-note')].find(n=>n.textContent.includes('节标题')).querySelector('.square').click()""")
        b.wait("document.querySelector('.quote-option input')?.checked&&document.querySelector('blockquote').innerText.includes('Observations')")
        b.script("g('modalClose').click()")
        first=b.request("/window",method="GET")
        second=b.request("/window/new",{"type":"tab"})["handle"]
        b.request("/window",{"handle":second})
        try:
            direct("page=1")
            b.wait("document.querySelectorAll('.reading-note').length===3")
            b.script("g('quickNote').click()")
            b.wait("g('commentText')")
            b.script("g('commentText').value='并发审阅摘要';g('commentText').dispatchEvent(new Event('input'))")
            b.request("/window",{"handle":first})
            b.script("g('quickNote').click()")
            b.wait("g('commentText')")
            save_comment(b,"补充图表数据说明")
            b.request("/window",{"handle":second})
            assert b.script("return g('commentText').value==='并发审阅摘要'")
            b.script("g('saveComment').click()")
            b.wait("document.querySelectorAll('.reading-note').length===5")
            assert b.script("return g('review').textContent.includes('补充图表数据说明')")
        finally:
            b.request("/window",{"handle":second})
            b.request("/window",method="DELETE")
            b.request("/window",{"handle":first})
        b.wait("document.querySelectorAll('.reading-note').length===5&&g('review').textContent.includes('并发审阅摘要')")
        b.script("""Object.defineProperty(navigator,"clipboard",{configurable:true,value:{writeText:async value=>{window.reviewCopy=value}}});
            g('copyList').click()""")
        b.wait("window.reviewCopy?.includes('文中意见')")
        checklist=b.script("return window.reviewCopy")
        assert all(word in checklist for word in ("fig:mean","间隔","第 2 页","补充图表数据","并发审阅","原文「Observations」"))
        assert "equal time" not in checklist and "token=" not in checklist and service.auth.token not in checklist
        assert b.script("return g('page').value==='2'")
        b.script("g('scrub').value='1';g('scrub').dispatchEvent(new Event('change'))")
        b.wait("g('page').value==='1'&&!g('jumpBack').hidden")
        b.script("g('jumpBack').click()")
        b.wait("g('page').value==='2'")
        b.script("g('zoom').value='width';g('zoom').dispatchEvent(new Event('change'))")
        b.script("g('galleryButton').click()")
        b.wait("document.querySelector('.figure-thumb canvas')")
        b.shot("gallery-mobile")
        b.script("document.querySelector('.figure-filter input').value='tab:error';document.querySelector('.figure-filter input').dispatchEvent(new Event('input'))")
        b.wait("document.querySelectorAll('.figure-card').length===1")
        b.script("document.querySelector('.figure-card').click()")
        b.wait("document.querySelector('.figure-actions .primary')&&document.querySelector('.figure-stage canvas')")
        b.script("document.querySelector('.figure-actions .primary').click()")
        b.wait("!g('modal').open&&g('page').value==='2'")
        b.script("g('theme').click();g('galleryButton').click()")
        b.wait("document.querySelector('.figure-thumb canvas')")
        b.script("document.querySelector('.figure-card').click()")
        b.wait("document.querySelector('.figure-stage canvas')")
        b.shot("figure-mobile")
        current=b.script("return document.querySelector('.figure-download').href")
        b.script("document.querySelector('.figure-comment').click()")
        b.wait("g('commentText')&&document.querySelector('.mark-frame canvas')")
        b.script("""document.querySelector('.mark-frame').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowUp'}))""")
        b.wait("!g('exportMark').disabled")
        save_comment(b,"原图特有的位置，换图后不应自动发给 Agent。")
        b.script("""[...document.querySelectorAll('.reading-note-link')].find(n=>n.textContent.includes('原图特有')).click()""")
        b.wait("document.querySelector('.figure-stage .region-recall')")
        (paper/"assets/signal.pdf").write_bytes((paper/"assets/observations.pdf").read_bytes())
        b.wait("document.querySelector('.figure-stage canvas')&&document.querySelector('.figure-download').href!=="+json.dumps(current))
        b.wait("g('fresh').textContent==='待重新编译'")
        b.script("g('modalClose').click();g('theme').click()")
        b.wait("document.querySelector('.reading-note .stale-note')")
        b.script("window.reviewCopy='';g('copyList').click()")
        b.wait("window.reviewCopy?.includes('文中意见')")
        assert "原图特有" not in b.script("return window.reviewCopy")
        b.script("document.querySelector('.reading-note .stale-note').parentElement.click()")
        b.wait("document.querySelector('.figure-stage canvas')&&document.querySelector('.figure-message').textContent.includes('旧标记')")
        assert b.script("return !document.querySelector('.figure-stage .region-recall')")
        b.script("g('modalClose').click()")
        old=b.script("return g('download').href")
        (paper/"build/experiment.pdf").write_bytes(b"%PDF-1.7")
        b.wait("g('fresh').textContent.includes('上一版')&&g('page').value==='2'&&!g('book').hidden&&g('download').hidden")
        b.script("g('quickNote').click()")
        b.wait("g('commentText')")
        b.script("g('commentText').value='保留这版的表格布局。';g('commentText').dispatchEvent(new Event('input'))")
        start=time.monotonic()
        rebuild()
        b.wait("g('remarkUpdates')&&!g('remarkUpdates').hidden")
        assert b.script("return g('commentText').value.includes('保留')&&g('download').hidden")
        b.script("g('saveComment').click()")
        b.wait("g('download').href!=="+json.dumps(old)+"&&g('fresh').textContent==='最新'&&g('page').value==='2'&&g('zoom').value==='width'&&document.querySelector('#book canvas')")
        b.wait("g('book').innerText.includes('regular intervals')")
        elapsed=time.monotonic()-start
        assert elapsed<30
        b.wait("!g('changeRail').hidden&&document.querySelector('.jump-chip[data-page=\"2\"]')")
        b.wait("g('quickNote').querySelector('em').hidden")
        b.size(1440,940)
        b.script("g('zoom').value='1';g('zoom').dispatchEvent(new Event('change'));g('prev').click()")
        b.wait("g('page').value==='1'")
        b.script("document.querySelector('.jump-chip[data-page=\"2\"]').click()")
        b.wait("g('page').value==='2'&&document.querySelector('#book [data-page=\"2\"] canvas')")
        b.shot("changes")
        b.script("document.querySelector('.open-comparison').click()")
        b.wait("!g('sidebook').hidden&&!g('leftbook').hidden&&g('changeRail').hidden")
        b.script("g('reviewPair').click()")
        b.wait("!g('book').hidden&&!g('changeRail').hidden")
        b.script("document.querySelector('.review-actions button:last-child').click()")
        b.wait("g('modal').open&&g('modalBody').innerText.includes('保留这版')&&g('modalBody').innerText.includes('间隔')")
        b.script("g('modalClose').click()")
        assert not b.script("return performance.getEntriesByType('resource').some(r=>/^https?:/.test(r.name)&&new URL(r.name).origin!==location.origin)")
        assert not (paper/".texview").exists()
        print(f"Verified direct paper/figure/search links, internal links, QR, column reading, two-tab notes, "
              f"Markdown, gallery updates and external build in {elapsed:.1f}s",flush=True)
    finally:
        service.close()

def run(captures,alignment_only=False,browser_type=Firefox,preview_only=False):
    with tempfile.TemporaryDirectory(prefix="texview-browser-") as work:
        tmp=Path(work)
        os.environ["TEXVIEW_HOME"]=str(tmp/"state")
        for name in ("minimal","chinese"):
            project=tmp/name
            project.mkdir()
            for item in (ROOT/"examples"/name).glob("*.tex"):
                shutil.copyfile(item,project/item.name)
        # Only in this test copy, add a one-pass PDF destination so the real
        # PDF.js outline can be exercised even without latexmk.
        tex=tmp/"minimal"/"main.tex"
        tex.write_text(tex.read_text().replace(r"\section{Observations}",
            r"\pdfdest name {obs} xyz\pdfoutline goto name {obs} {Observations}"+"\n"+r"\section{Observations}"))
        args=tv.options(["serve",str(tmp/"minimal"),str(tmp/"chinese"),"--build","--snapshot-source",
                         "--bind","127.0.0.1","--port","0"])
        app=tv.App(args)
        class Observed(tv.H):
            def do_GET(self):
                if self.path=="/api/state" and self.server.interrupt_poll:
                    self.server.interrupt_poll=False
                    return self.js({"error":"simulated outage"},503)
                if "Range" in self.headers:
                    self.server.range_requests.append(self.headers["Range"])
                return super().do_GET()

        with tv.Server((args.bind,0),Observed) as http:
            http.range_requests=[]
            http.interrupt_poll=False
            http.app=app
            serving=threading.Thread(target=http.serve_forever,daemon=True)
            serving.start()
            try:
                with browser_type(tmp,captures).running() as browser:
                    if preview_only:
                        check_preview(browser,tmp,http)
                        return
                    if not alignment_only:
                        app.start()
                        exercise(browser,app,tmp,"http://127.0.0.1:"+str(http.server_port),http)
                        app.close()
                        check_external(browser,tmp,http)
                        check_preview(browser,tmp,http)
                    http.range_requests.clear()
                    check_alignment(browser,tmp,http)
            finally:
                http.shutdown()
                serving.join(3)
                app.close()
    print(browser_type.__name__+" UI checks passed")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots",type=Path)
    parser.add_argument("--alignment-only",action="store_true")
    parser.add_argument("--preview-only",action="store_true")
    parser.add_argument("--browser",choices=["firefox","chromium"],default="firefox")
    options=parser.parse_args()
    run(options.screenshots,options.alignment_only,Chromium if options.browser=="chromium" else Firefox,options.preview_only)
