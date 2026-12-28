#!/usr/bin/env python3
"""Browser smoke tests for the native access-token and standalone OpenSSH login pages."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit

from check_browser import Chromium, Firefox, ROOT, paged_pdf, tv, until
from check_library_ssh import server_fixture, stop_own_child
from library_launcher import render


def token_page(b,tmp):
    src=tmp/"sample.pdf"
    src.write_bytes(paged_pdf(["Abstract","Introduction"]))
    record=tv.Library().register(tv.options(["add",str(src)]))
    app=tv.App(tv.options(["library","--port","0"]))
    with tv.Server(("127.0.0.1",0),tv.H) as server:
        server.app=app
        app.start()
        t=threading.Thread(target=server.serve_forever,daemon=True)
        t.start()
        try:
            origin=f"http://127.0.0.1:{server.server_port}"
            b.size(1280,826)
            b.request("/url",{"url":origin+record["href"]+"&ticket=expired#page=2"})
            b.wait("g('token') && !g('message').hidden && !location.search.includes('ticket')")
            b.script("g('token').value='wrong';g('enter').click()")
            b.wait("!g('enter').disabled && g('message').textContent.includes('不正确')")
            assert b.script("return !g('token').value && !location.search.includes('wrong')")
            b.request("/refresh",{})
            b.wait("g('token') && g('message').hidden")
            b.shot("login-token")
            b.script("g('token').value=arguments[0];g('enter').click()",app.auth.token)
            b.wait("g('book')?.querySelector('canvas') && g('page').value==='2'")
            assert b.script("return !document.cookie && !location.search.includes('token') && !location.search.includes('ticket')")
            print("PASS · token login, bad passcode, expired ticket and original destination")
        finally:
            app.close()
            server.shutdown()
            t.join(4)


def request(port,path,body=None,headers=None):
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=12)
    try:
        conn.request("POST" if body is not None else "GET",path,
                     body=None if body is None else json.dumps(body),headers=headers or {})
        r=conn.getresponse()
        return r.status,dict(r.getheaders()),r.read()
    finally:
        conn.close()


def private_site(b,script):
    """Run the same executable as the unit, keeping all data on loopback."""
    from configure_site import configure
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    configure("127.0.0.1",port,"127.0.0.1/32",allow_organize=True,apply=True)
    conf,_=tv.read_site()
    origin=f"http://127.0.0.1:{port}/"
    for restart in (False,True):
        proc=subprocess.Popen(["/usr/bin/python3","-IB",script,"library","--site"],stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,cwd=tv.management_home(),text=True)
        try:
            def ready():
                if proc.poll() is not None:
                    raise RuntimeError("Test site did not stay up")
                try:
                    info=tv.query_instance(port,"status")
                    assert info["site"] and info["pid"]==proc.pid
                    return info
                except tv.NoInstance:
                    return None
            status=until(ready)
            b.size(1280,820)
            b.request("/url",{"url":origin})
            b.wait("g('token') && g('title').textContent==='登录私人论文库'")
            if not restart:
                b.shot("private-site")
            b.script("g('token').value=arguments[0];g('enter').click()",conf["token"])
            b.wait("g('items')?.querySelector('.entry') && !g('items').querySelector('.star')")
            assert b.script("return !location.search && !document.cookie")
            if restart:
                b.wait("g('items').querySelector('.saved')")
                b.script("g('account').click();g('details').querySelector('.signOut').click()")
                b.wait("g('token')")
                b.script("g('token').value=arguments[0];g('enter').click()",conf["organizer_token"])
                b.wait("g('items')?.querySelector('.star[aria-pressed=true]')")
                deep=b.script("return g('items').querySelector('.paperName').href")
                assert deep.startswith(origin+"#project=")
                b.script("g('account').click();g('details').querySelector('.signOut').click()")
                b.wait("g('token')")
                b.request("/url",{"url":deep+"&tab=papers"})
                b.wait("g('token')")
                b.script("g('token').value=arguments[0];g('enter').click()",conf["token"])
                b.wait("g('projectSpace')?.querySelector('.paperCard') && g('shelfPage').hidden")
                assert b.script("return location.href===arguments[0] && !document.cookie && !g('projectSpace').querySelector('.star')",deep+"&tab=papers")
                b.wait("document.querySelectorAll('.paperCard').length===3 && document.querySelector('.openPair')")
                assert b.script("""return new Set([...g('paperFilter').options].map(o=>o.textContent)).size===4
                              && !document.querySelector('.paperCard .getPdf').hidden""")
                b.script("document.querySelector('.openPair').click()")
                b.wait("g('sheet').open && g('details').querySelector('.choosePair')")
                b.script("""const picks=[...g('details').querySelectorAll('.choosePair select')];
                 picks.forEach((node,index)=>{node.selectedIndex=index+1;node.dispatchEvent(new Event('change'))});
                 g('details').querySelector('.primary').click()""")
                b.wait("g('parallel').open && !g('pairLock').disabled && document.querySelectorAll('.sideDoc').length===2")
                choice=b.script("""const f=document.querySelector('.sideDoc');
                   const opt=[...f.options].find(o=>!o.disabled && !o.selected);
                   f.value=opt.value;f.dispatchEvent(new Event('change'));return opt.value""")
                b.wait("!g('pairLock').disabled && document.querySelector('.sideDoc').value==="+json.dumps(choice))
                assert b.script("""return document.querySelectorAll('.pairReader canvas').length>0 &&
                    document.querySelector('.sideDoc').value!==document.querySelectorAll('.sideDoc')[1].value""")
                b.script("g('pairClose').click()")
                print("PASS · reader-only comparison, duplicate titles and switching the active manuscript")
            else:
                b.script("g('account').click()")
                b.wait("g('organizerToken') && g('sheet').open")
                b.size(360,754)
                assert b.script("return g('sheet').scrollWidth<=g('sheet').clientWidth+1")
                b.shot("private-organize")
                b.script("g('organizerToken').value='bad';g('switchAccess').click()")
                b.wait("!document.querySelector('.accessError').hidden && !g('organizerToken').value")
                b.script("g('organizerToken').value=arguments[0];g('switchAccess').click()",conf["organizer_token"])
                b.wait("!g('sheet').open && g('items').querySelector('.star')")
                b.script("g('items').querySelector('.star').click()")
                b.wait("g('items').querySelector('.star[aria-pressed=true]')")
                b.script("g('account').click();g('switchAccess').click()")
                b.wait("!g('sheet').open && !g('items').querySelector('.star') && g('items').querySelector('.saved')")
            tv.query_instance(port,"stop",expected=status["id"])
            assert proc.wait(10)==0
            logs=proc.stdout.read()
            assert conf["token"] not in logs and conf["organizer_token"] not in logs
        finally:
            stop_own_child(proc)
            proc.stdout.close()
    print("PASS · private login, separate organizer, downgrade, restart, saved star and token-free output",flush=True)


def web_session(b,pwsh,script):
    with server_fixture(script) as (root,env,_,remote,listener,user,_,stack,_):
        # A private OpenSSH client has access to the test sshd alone. No user's
        # settings or keyring. The server only permits the configured loopback forward.
        directory=root/"Windows"/"System32"/"OpenSSH"
        directory.mkdir(parents=True)
        wrapper=directory/"ssh.exe"
        ssh=shlex.join(["/usr/bin/ssh","-F","/dev/null","-i",str(root/"guest"),"-o","IdentitiesOnly=yes",
                       "-o","IdentityAgent=none","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
                       "-o","UserKnownHostsFile="+str(root/"known")])
        wrapper.write_text("""#!/bin/sh
case " $* " in
  *" wait-for-user "*) exec sleep 30 ;;
  *" broken "*) exit 1 ;;
  *"@127.0.0.1 python3 "*) ;;
  *) exit 1 ;;
esac
exec """+ssh+' "$@"\n')
        wrapper.chmod(0o700)
        path=root/"Library launcher 空格.cmd"
        path.write_bytes(render())
        assert path.read_bytes()==(ROOT/"client/texview-library.cmd").read_bytes()
        start=re.search(r' -Command "([^"\r\n]+)"',path.read_text())[1]
        # Run the exact command and embedded script. Only dispatching a desktop URL
        # and selecting the sshd's pre-authorized port need a headless substitute.
        config=root/"profile"
        config.mkdir()
        launch=root/"open-url"
        harness=(
            "function Start-Process { param([string]$FilePath) [IO.File]::WriteAllText($env:TV_TEST_URL,$FilePath) }; "
            "function Get-Random { param([int]$Minimum,[int]$Maximum) return [int]$env:TV_TEST_PORT }; "+start)
        args=[pwsh,"-NoLogo","-NoProfile","-NonInteractive","-Command",harness]
        data={**env,"LOCALAPPDATA":str(config),"HOME":str(config),"XDG_CACHE_HOME":str(config),
              "WINDIR":str(root/"Windows"),"POWERSHELL_TELEMETRY_OPTOUT":"1","POWERSHELL_UPDATECHECK":"Off",
              "TEXVIEW_WINDOWS_LAUNCHER":str(path),"TV_TEST_URL":str(launch),"TV_TEST_PORT":str(remote)}
        child=subprocess.Popen(args,cwd=root,env=data,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        stack.callback(stop_own_child,child)
        def uri():
            if child.poll() is not None:
                raise RuntimeError(child.stdout.read()[-1200:])
            if launch.exists():
                value=launch.read_text()
                if re.fullmatch(r"http://127.0.0.1:\d+/#\w{64}",value):
                    return urlsplit(value)
        url=until(uri)
        port=url.port
        authority=url.netloc
        expected={"Origin":"http://"+authority,"X-Texview-Launch":url.fragment,"Content-Type":"application/json"}
        code,h,page=request(port,"/")
        assert code==200 and b'type="password"' not in page and url.fragment.encode() not in page
        assert "nonce-" in h["Content-Security-Policy"] and b"{{nonce}}" not in page
        for patch in ({"Host":"example.invalid"},{"Origin":"http://example.invalid"},
                      {"Sec-Fetch-Site":"cross-site"},{"X-Texview-Launch":"not-a-key"},{"Content-Type":"text/plain"}):
            assert request(port,"/api/info",{},dict(expected,**patch))[0]==403,patch
        valid={"server":"lab-server","user":"researcher","port":"","remember":False}
        for patch in ({"server":"not a server"},{"user":"-o"},{"port":"65536"},{"server":"example.org/dir"},
                      {"remember":"1"},{"other":"x"},{"server":"-F"},{"port":"0"},{"server":"a\nb"}):
            code,_,reply=request(port,"/api/connect",dict(valid,**patch),expected)
            assert code==200 and json.loads(reply)["state"]=="error",(code,reply[:300])
        assert request(port,"/api/cancel",{},expected)[0]==200
        assert not (config/"texview/library-login.json").exists()
        b.size(1350,865)
        b.request("/url",{"url":url.geturl()})
        b.wait("g('fields')&&!g('fields').disabled && !location.hash")
        if b.script("return document.documentElement.dataset.theme==='dark'"):
            b.script("g('theme').click()")
        b.script("""const clip=new DataTransfer();clip.setData('text/plain','ssh -p 2222 researcher@lab-server');
          const event=new Event('paste',{cancelable:true});Object.defineProperty(event,'clipboardData',{value:clip});
          g('server').dispatchEvent(event)""")
        b.wait("g('preview').innerText==='ssh -p 2222 researcher@lab-server' && !g('advanced').hidden")
        b.script("""const clip=new DataTransfer();clip.setData('text/plain','researcher@lab-server');
          const event=new Event('paste',{cancelable:true});Object.defineProperty(event,'clipboardData',{value:clip});
          g('server').dispatchEvent(event)""")
        b.wait("g('preview').innerText==='ssh researcher@lab-server'")
        b.shot("login-ssh")
        b.script("g('language').click()")
        b.wait("document.documentElement.lang==='en'&&g('title').textContent.includes('Connect')&&g('buttonText').textContent.includes('Connect')")
        assert b.script("return g('server').value==='lab-server' && g('loginName').value==='researcher' && g('preview').textContent==='ssh researcher@lab-server'")
        b.shot("login-ssh-en")
        b.script("g('language').click()")
        b.wait("g('title').textContent.includes('连接')")
        b.script("g('theme').click();g('portToggle').click();g('sshPort').value='2222';g('sshPort').dispatchEvent(new Event('input'))")
        b.wait("g('preview').innerText==='ssh -p 2222 researcher@lab-server'")
        b.shot("login-dark")
        b.script("g('theme').click();g('sshPort').value='99999';g('enter').click()")
        b.wait("!g('message').hidden && g('message').textContent.includes('65535')")
        b.script("g('sshPort').value='';g('sshPort').dispatchEvent(new Event('input'));g('portToggle').click()")
        for w in (860,720,665,390,320):
            b.size(w,838)
            assert b.script("return document.documentElement.scrollWidth<=innerWidth+1 && g('enter').getBoundingClientRect().right<=innerWidth"),w
            if w==390:
                b.script("g('message').hidden=true")
                b.shot("login-mobile")
        b.size(1280,820)
        b.script("g('server').value='wait-for-user';g('loginName').value='';g('enter').click()")
        b.wait("!g('cancel').hidden && g('message').textContent.includes('等待系统')")
        b.script("g('language').click()")
        b.wait("g('message').textContent.includes('Waiting for OpenSSH')&&g('buttonText').textContent.includes('Connecting')")
        b.script("g('language').click()")
        b.script("g('cancel').click()")
        b.wait("g('cancel').hidden && !g('fields').disabled && g('message').textContent.includes('已取消')")
        b.script("g('server').value='broken';g('remember').checked=true;g('enter').click()")
        b.wait("g('message').textContent.includes('没有成功')&&!g('enter').disabled")
        assert not (config/"texview/library-login.json").exists()
        b.request("/refresh",{})
        b.wait("g('server')?.value==='broken' && !g('fields').disabled && !location.hash")
        b.script("g('language').click()")
        b.wait("g('buttonText').textContent.includes('Connect')")
        src=root/"sample.pdf"
        src.write_bytes(paged_pdf(["Example","Conclusion"]))
        subprocess.run(["python3","-B",script,"add",src,"--name","Example","--json"],cwd=root,env=env,
                       stdout=subprocess.DEVNULL,check=True,timeout=12)
        b.script("""g('server').value='127.0.0.1';g('loginName').value=arguments[0];g('sshPort').value=arguments[1];
          g('remember').checked=true;g('server').dispatchEvent(new Event('input'));g('enter').click()""",user,str(listener))
        b.wait("g('items')?.querySelector('.entry') && !location.search",28)
        assert b.script("return !document.cookie && g('items').textContent.includes('Example') && document.documentElement.lang==='en'")
        assert json.loads((config/"texview/library-login.json").read_text())=={
            "server":"127.0.0.1","user":user,"port":str(listener),"remember":True}
        with socket.socket() as sock:
            assert sock.connect_ex(("127.0.0.1",port))!=0
        status=json.loads(subprocess.check_output(["python3","-B",script,"status","--json","--port",str(remote)],env=env,timeout=8))
        assert status["library"] and status["organize"] and status["projects"]==1
        subprocess.run(["python3","-B",script,"stop","--if-id",status["id"],"--port",str(remote)],
                       check=True,stdout=subprocess.DEVNULL,env=env,timeout=10)
        assert child.wait(10)==0,child.stdout.read()[-550:]
        print("PASS · generated bootstrap, nonce, validation, cancel/retry, OpenSSH, authenticated library, local port shutdown")


def run(args):
    with tempfile.TemporaryDirectory(prefix="texview-login-") as work:
        tmp=Path(work)
        os.environ["TEXVIEW_HOME"]=str(tmp/"state")
        browser = Chromium if args.browser == "chromium" else Firefox
        with browser(tmp,args.screenshots).running() as b:
            token_page(b,tmp)
            for filename,pages in (("draft.pdf","XYZ"),("translated.pdf","ABCD")):
                path=tmp/filename
                path.write_bytes(paged_pdf(pages))
                tv.Library().register(tv.options(["add",str(path),"--name","Alternative manuscript"]))
            private_site(b,args.script.resolve(strict=True))
            if args.powershell:
                web_session(b,args.powershell,args.script.resolve(strict=True))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("firefox", "chromium"), default="firefox")
    parser.add_argument("--screenshots",type=Path)
    parser.add_argument("--script",type=Path,default=ROOT/"scripts/texview.py")
    parser.add_argument("--powershell",help="Test the generated launcher too, using Linux pwsh and a temporary loopback sshd")
    run(parser.parse_args())
