#!/usr/bin/env python3
"""Run the real HTTP/CLI checks on loopback, using disposable copies only."""
import argparse
import contextlib
import select
import http.client
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]


def wait_for(read,timeout=30):
    started=time.monotonic()
    while time.monotonic()-started<timeout:
        if result:=read():
            return result
        time.sleep(.2)
    raise TimeoutError("未在规定时间观察到更新")


def check_foreground(tmp,env):
    """Use the documented command verbatim while confining all listeners to loopback."""
    demo=Path(tmp)/"smoke"
    project=demo/"examples"/"minimal"
    project.mkdir(parents=True)
    for item in (ROOT/"examples/minimal").glob("*.tex"):
        shutil.copyfile(item,project/item.name)
    (demo/"texview.py").symlink_to(ROOT/"texview.py")
    settings=demo/"config"
    settings.mkdir()
    (settings/"config.toml").write_text('bind = "127.0.0.1"\nport = 0\n')
    run_env={**env,"TEXVIEW_HOME":str(settings),"PYTHONDONTWRITEBYTECODE":"1"}
    cmd=["python3","texview.py","serve","examples/minimal","--build"]
    with subprocess.Popen(cmd,cwd=demo,env=run_env,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,text=True) as proc:
        try:
            wait_for(lambda:proc.poll() is not None or (project/"main.pdf").exists())
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
            try:
                output,_=proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(8)
                raise
        assert proc.returncode==0 and (project/"main.pdf").read_bytes().startswith(b"%PDF-")
        assert "http://127.0.0.1:" in output and "?token=" in output and "█" in output
        assert "1 份主稿" in output and "自动构建开启" in output
    print("英文示例一行启动、随机端口、终端 URL、二维码和构建通过。")


def run(build):
    with tempfile.TemporaryDirectory(prefix="texview-live-") as tmp:
        env={**os.environ,"TEXVIEW_HOME":str(Path(tmp)/"home")}
        if build:
            check_foreground(tmp,env)
        target=Path(tmp)/"minimal"
        shutil.copytree(ROOT/"examples/minimal",target,
                        ignore=shutil.ignore_patterns(".texview","*.pdf","*.log","*.aux"))
        if not build:
            (target/"main.pdf").write_bytes(b"%PDF-1.4\n0123456789\n%%EOF\n")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1",0))
            port=probe.getsockname()[1]
        def cli(*args,check=True):
            return subprocess.run([sys.executable,"-B",str(ROOT/"texview.py"),*args,"--port",str(port)],
                                  cwd=tmp,env=env,capture_output=True,text=True,check=check,timeout=15)
        def query(cmd):
            return json.loads(cli(cmd,"--json").stdout)
        def request(path,headers=None):
            conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
            try:
                conn.request("GET",path,headers=headers or {})
                r=conn.getresponse()
                return r.status,dict(r.getheaders()),r.read()
            finally:
                conn.close()
        instance=None
        child=None
        session=None
        try:
            cmd=["serve",str(target),"--bind","127.0.0.1","--detach"]
            if build:
                cmd.extend(["--build","--snapshot-source"])
            result=cli(*cmd)
            instance=query("status")
            assert "http://127.0.0.1" in result.stdout and "█" in result.stdout
            assert instance["mains"]==1 and instance["token"]
            assert int((Path(env["TEXVIEW_HOME"])/f"texview-{port}.pid").read_text())==instance["pid"]
            assert request("/")[0]==401
            assert request("/api/state")[0]==401
            q=urlsplit(query("open")["url"]).query
            code,h,_=request("/?"+q)
            assert code==200 and "HttpOnly" in h["Set-Cookie"]
            session={"Cookie":h["Set-Cookie"].split(";")[0]}
            def get(path):
                status,_,data=request(path,session)
                assert status==200, (path,status)
                return json.loads(data)
            assert get("/api/projects")==["minimal"]
            assert request("/f/minimal/../../etc/passwd",session)[0]==404
            conflict=cli("serve",str(target),"--bind","127.0.0.1",check=False)
            assert conflict.returncode!=0 and "--port" in conflict.stderr
            assert query("status")["id"]==instance["id"]
            child=subprocess.Popen([sys.executable,"-B",str(ROOT/"texview.py"),"open","--port",
                                    str(port),"--ssh-session"],stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE,cwd=tmp,env=env,text=True)
            marker,identity,ticket=child.stdout.readline().strip().split()
            assert marker=="TEXVIEW1" and instance["id"]==identity
            assert request("/?ticket="+ticket)[0]==200
            assert request("/?ticket="+ticket)[0]==401
            child.stdin.close()
            child.wait(5)
            if build:
                history="/api/history?p=minimal&m=main.tex"
                wait_for(lambda:get(history))
                src=target/"observations.tex"
                original=src.read_text()
                t0=time.monotonic()
                src.write_text(original+"\nAn additional observation.\n")
                wait_for(lambda:len(get(history))>=2)
                print(f"保存到新版本可见耗时 {time.monotonic()-t0:.2f} s")
                src.write_text("Example\n\\intentionallyUndefinedCommand\n")
                log="/api/log?p=minimal&m=main.tex"
                wait_for(lambda:get(log).get("status")=="failed")
                d=get(log)["diagnostics"][0]
                assert d["line"]==2 and d["file"]=="observations.tex"
            s,h,data=request("/f/minimal/main.pdf",{**session,"Range":"bytes=0-4"})
            assert s==206 and data==b"%PDF-"
        finally:
            if child is not None and child.poll() is None:
                child.terminate()
                child.wait(5)
            if instance and query("status")["id"]==instance["id"]:
                cli("stop","--if-id",instance["id"])
                wait_for(lambda:not (Path(env["TEXVIEW_HOME"])/f"texview-{port}.pid").exists(),8)
        print("HTTP、后台进程、端口冲突、票据、Range 和受控停止均通过。")
        # A persistent library can start empty; agents need only write their own catalog.
        instance=json.loads(cli("library","--detach","--json").stdout)
        try:
            assert instance.get("library") and not instance["organize"] and instance["projects"]==0
            assert instance["bind"]=="127.0.0.1" and instance["token"] and instance["pdf_only"]
            assert query("status")["id"]==instance["id"] and request("/api/library")[0]==401
            code,headers,page=request("/?"+urlsplit(instance["url"]).query)
            assert code==200 and b"library.js" in page
            cookie={"Cookie":headers["Set-Cookie"].split(";")[0]}
            item=json.loads(subprocess.check_output([sys.executable,"-B",ROOT/"texview.py","add",target,"--json"],
                                                   env=env,cwd=tmp,timeout=10))
            def rows():
                return json.loads(request("/api/library",cookie)[2])["items"]
            wait_for(lambda:rows() and rows()[0]["status"]!="scanning")
            assert rows()[0]["id"]==item["id"] and query("status")["projects"]==1
            assert "占用" in cli("library","--detach",check=False).stderr
            assert query("status")["id"]==instance["id"]
        finally:
            if query("status")["id"]==instance["id"]:
                cli("stop","--if-id",instance["id"])
                wait_for(lambda:not (Path(env["TEXVIEW_HOME"])/f"texview-{port}.pid").exists(),8)
        print("独立项目库空库启动、后台接收登记、占用保护和按实例退出通过。")

        own=Path(tmp)/"论文 草案 'a' & $(test) 2026"
        own.mkdir()
        shutil.copyfile(target/"main.tex",own/"main.tex")
        shutil.copyfile(target/"main.pdf",own/"main.pdf")
        pidfile=Path(env["TEXVIEW_HOME"])/f"texview-{port}.pid"

        @contextlib.contextmanager
        def launch(*flags,expected="",busy=False,directory=own,expect_stop=False):
            process=subprocess.Popen([sys.executable,"-B",str(ROOT/"texview.py"),"serve","--port",str(port),
                                      "--ssh-session","--project-stdin",*flags],stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=tmp,env=env)
            with process:
                try:
                    packet={"profile":"8"*32,"instance":expected,"path":str(directory)}
                    process.stdin.write((json.dumps(packet,ensure_ascii=False)+"\r\n").encode())
                    process.stdin.flush()
                    assert select.select([process.stdout],[],[],10)[0],"没有握手响应"
                    line=process.stdout.readline().decode().strip()
                    if busy:
                        assert line=="TEXVIEW_PORT_BUSY"
                        yield None
                    else:
                        assert line.startswith("TEXVIEW1 "),process.stderr.read(512)
                        marker,identity,ticket=line.split()
                        status,headers,_=request("/?ticket="+ticket)
                        assert status==200 and headers["X-Texview-Instance"]==identity
                        assert request("/?ticket="+ticket)[0]==401
                        yield identity
                        if expect_stop:
                            assert process.wait(9)==0,"主动停止后，已连接的窗口不应再次重连"
                finally:
                    process.stdin.close()
                    try:
                        process.wait(7)
                    except subprocess.TimeoutExpired:
                        process.terminate()
                        process.wait(6)
        with launch() as identity:
            state=query("status")
            assert not state["build"] and not state["track_pdf"] and not state["managed"]
            assert state["bind"]=="127.0.0.1" and state["id"]==identity and not pidfile.exists()
            assert not (own/".texview").exists()
        assert cli("status",check=False).returncode!=0

        managed=None
        flags=["--keep-running","--track-pdf","--pdf-only"]
        try:
            with launch(*flags) as managed:
                state=query("status")
                assert state["managed"] and state["pdf_only"] and state["track_pdf"] and not state["build"]
                assert state["id"]==managed and pidfile.is_file()
            assert query("status")["id"]==managed
            with launch(*flags,expected=managed) as reconnected:
                assert reconnected==managed
            for args,root,identity in ((["--keep-running"],own,managed),(flags,target,managed),(flags,own,"0"*32)):
                with launch(*args,expected=identity,busy=True,directory=root):
                    assert query("status")["id"]==managed
            mismatch=cli("stop","--if-id","0"*32,check=False)
            assert mismatch.returncode!=0 and "TEXVIEW_NOT_RUNNING" in mismatch.stdout
            assert query("status")["id"]==managed
            if build:
                wait_for(lambda:list((own/".texview/history").glob("*.pdf")))
            with launch(*flags,expected=managed,expect_stop=True):
                cli("stop","--if-id",managed)
                wait_for(lambda:not pidfile.exists(),8)
                managed=None
        finally:
            if managed:
                cli("stop","--if-id",managed)
                wait_for(lambda:not pidfile.exists(),8)
        print("SSH 项目目录、关闭退出、后台常驻、重连、模式冲突和实例校验通过。")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build",action="store_true",help="在临时副本中编译、修改和故意引入错误")
    args=parser.parse_args()
    try:
        run(args.build)
    except PermissionError as e:
        parser.exit(2,f"当前环境未允许本地套接字等必需操作，未完成联网验收。{e}\n")
