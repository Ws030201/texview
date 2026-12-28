#!/usr/bin/env python3
"""Run the Agent shortcut against a disposable paper, on loopback only."""
import argparse
import contextlib
import http.client
import ipaddress
import shutil
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]


def check(script):
    with tempfile.TemporaryDirectory(prefix="texview-paper-") as tmp:
        base=Path(tmp)
        paper=base/"论文 A"
        paper.mkdir()
        home=base/"config"
        env={**os.environ,"TEXVIEW_HOME":str(home),"PYTHONDONTWRITEBYTECODE":"1"}
        (paper/"paper.tex").write_text(r"""\documentclass{article}
\begin{document}
\begin{figure}\includegraphics{images/chart}\caption{One experiment}\end{figure}
\end{document}""")
        (paper/"images").mkdir()
        (paper/"images/chart.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (paper/"notes.pdf").write_bytes(b"%PDF-1.6\nhidden\n")
        pdf=paper/"paper.pdf"
        preview=["preview",".","--bind","127.0.0.1","--detach","--json"]
        run=[sys.executable,"-B",str(script.resolve())]

        def cli(*args):
            proc=subprocess.run(run+list(args),cwd=paper,env=env,text=True,capture_output=True,timeout=18)
            if proc.returncode:
                raise RuntimeError(proc.stderr or "CLI exited without output")
            return json.loads(proc.stdout)

        def request(port,path,cookie=""):
            c=http.client.HTTPConnection("127.0.0.1",port,timeout=4)
            try:
                c.request("GET",path,headers={"Cookie":cookie})
                r=c.getresponse()
                return r.status,dict(r.getheaders()),r.read()
            finally:
                c.close()

        startups={}

        def remember(data):
            assert data["bind"]=="127.0.0.1" and data["preview"]
            startups[data["id"]]=data["port"]
            return data

        def stop(ident,port):
            result=cli("stop","--port",str(port),"--if-id",ident,"--json")
            assert result["stopping"]
            for _ in range(70):
                if not (home/f"texview-{port}.pid").exists():
                    break
                time.sleep(.05)
            assert not (home/f"texview-{port}.pid").exists()
            del startups[ident]

        try:
            info=remember(cli(*preview))
            port=info["port"]
            assert info["status"]=="missing" and info["figures"]==1 and not info["reused"]
            assert info["token"] and not info["build"] and not info["track_pdf"]
            assert "token=" in urlsplit(info["url"]).query
            assert info["figures_url"]==info["url"]+"#figures"
            assert request(port,"/api/state")[0]==401
            status,headers,_=request(port,"/?"+urlsplit(info["url"]).query)
            assert status==200 and "HttpOnly" in headers["Set-Cookie"]
            cookie=headers["Set-Cookie"].split(";")[0]
            prefix=b"%PDF-1.4\nupdated\n"
            pdf.write_bytes(prefix+b"xref\n0 1\n0000000000 65535 f \ntrailer\n<< /Size 1 >>\nstartxref\n"+
                            str(len(prefix)).encode()+b"\n%%EOF\n")
            after=remember(cli(*preview,"--main","paper.tex"))
            assert after["reused"] and after["url"]==info["url"] and after["status"]=="ready"
            assert after["pdf"]=="paper.pdf"
            for flag,value,suffix in [("--page","2","#page=2"),("--figure","figure 1","#figure=figure+1"),
                                      ("--find","a & b","#find=a+%26+b")]:
                target=remember(cli(*preview,flag,value))
                assert target["reused"] and target["id"]==info["id"]
                assert target["paper_url"]==info["url"] and target["url"]==info["url"]+suffix
            assert request(port,"/f/%E8%AE%BA%E6%96%87%20A/paper.pdf",cookie)[2]==pdf.read_bytes()
            assert request(port,"/f/%E8%AE%BA%E6%96%87%20A/notes.pdf",cookie)[0]==404
            assert not (paper/".texview").exists()
            assert "token=" not in cli("status","--port",str(port),"--json")["url"]
            stop(info["id"],port)
            print("首次无 PDF、同一链接接收新稿、口令与单篇隔离、按实例退出通过。")
            directed=remember(cli(*preview,"--find","temporary search phrase"))
            assert directed["url"].endswith("#find=temporary+search+phrase")
            assert not directed["reused"] and directed["port"]==port
            assert b"temporary search phrase" not in Path(f"/proc/{directed['pid']}/cmdline").read_bytes()
            again=remember(cli(*preview))
            assert again["reused"] and again["id"]==directed["id"] and again["url"]==directed["paper_url"]
            stop(directed["id"],directed["port"])
            print("直达链接首次启动、进程参数不保留检索内容及复用原端口通过。")
            # Occupy only the port previously allocated to this disposable project.
            with socket.socket() as occupied:
                occupied.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                for _ in range(40):
                    try:
                        occupied.bind(("127.0.0.1",port))
                        break
                    except OSError:
                        time.sleep(.05)
                occupied.listen(1)
                # Simulate two writing agents requesting the same preview at once.
                with contextlib.ExitStack() as stack:
                    processes=[stack.enter_context(subprocess.Popen(run+preview,cwd=paper,env=env,text=True,
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE)) for _ in range(2)]
                    results=[]
                    for proc in processes:
                        out,err=proc.communicate(timeout=20)
                        if proc.returncode:
                            raise RuntimeError(err)
                        results.append(remember(json.loads(out)))
                assert all(r["port"]!=port for r in results)
                assert results[0]["id"]==results[1]["id"]
                assert sorted(r["reused"] for r in results)==[False,True]
                assert occupied.getsockname()[1]==port
            third=remember(cli(*preview))
            assert third["reused"] and third["url"]==results[0]["url"]
            assert len(list(home.iterdir()))==1
            print("冲突自动换端口、同时调用只启动一个实例、原端口释放后继续复用通过。")
        finally:
            for ident,port in list(startups.items()):
                stop(ident,port)
        assert not list(home.iterdir())


def check_lan(script):
    """An explicit short-lived, authenticated LAN smoke test, with no user content."""
    with tempfile.TemporaryDirectory(prefix="texview-lan-") as tmp:
        path=Path(tmp)
        paper=path/"temporary"
        paper.mkdir()
        for src in (ROOT/"examples/minimal").glob("*.tex"):
            shutil.copyfile(src,paper/src.name)
        env={**os.environ,"TEXVIEW_HOME":str(path/"control"),"PYTHONDONTWRITEBYTECODE":"1"}
        subprocess.run(["pdflatex","-no-shell-escape","-interaction=nonstopmode","-halt-on-error","main.tex"],
                       cwd=paper,env=env,check=True,timeout=30,stdout=subprocess.DEVNULL)
        def cli(*flags):
            return json.loads(subprocess.check_output([sys.executable,"-B",str(script.resolve()),*flags,"--json"],
                                                      cwd=paper,env=env,timeout=15))
        info=cli("preview",".","--detach")
        try:
            url=urlsplit(info["url"])
            assert info["bind"]==url.hostname and not ipaddress.ip_address(url.hostname).is_loopback
            assert ipaddress.ip_address(url.hostname).is_private and info["status"]=="ready"
            assert 24000<=url.port<32000
            def request(route,headers=None):
                conn=http.client.HTTPConnection(url.hostname,url.port,timeout=4)
                try:
                    conn.request("GET",route,headers=headers or {})
                    response=conn.getresponse()
                    return response.status,dict(response.getheaders()),response.read()
                finally:
                    conn.close()
            assert request("/api/files?p=temporary")[0]==401
            status,headers,_=request("/?"+url.query)
            assert status==200 and headers["X-Texview-Instance"]==info["id"]
            auth={"Cookie":headers["Set-Cookie"].split(";")[0],"Range":"bytes=0-4"}
            status,_,body=request("/f/temporary/main.pdf",auth)
            assert status==206 and body==b"%PDF-"
            assert request("/f/temporary/main.tex",auth)[0]==403
            assert request("/static/figures.js",{"Cookie":auth["Cookie"]})[0]==200
            assert cli("preview",".","--detach")["url"]==info["url"]
            print("LAN",url.hostname,"实测自动选网卡、鉴权、PDF 分段加载、隐藏源码和复用链接通过。")
        finally:
            closed=cli("preview",".","--close")
            if not closed.get("stopping"):
                closed=cli("stop","--port",str(info["port"]),"--if-id",info["id"])
            assert closed["id"]==info["id"] and closed["stopping"]
            for _ in range(60):
                if not list((path/"control").iterdir()):
                    break
                time.sleep(.05)
            assert not list((path/"control").iterdir())
        assert not cli("preview",".","--close")["stopping"]
        print("已通过预览身份关闭临时示例，未残留 PID 记录。")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script",type=Path,default=ROOT/"scripts/texview.py")
    parser.add_argument("--lan",action="store_true",help="在自动选择的局域网地址上短暂分享临时英文示例并自检")
    args=parser.parse_args()
    (check_lan if args.lan else check)(args.script)
