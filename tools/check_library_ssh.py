#!/usr/bin/env python3
"""Optional Linux OpenSSH smoke test. Only loopback and temporary keys/fixtures."""
import argparse
import contextlib
import getpass
import http.client
import json
import os
from pathlib import Path
import re
import select
import shlex
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlencode

from check_browser import ROOT, paged_pdf, until


def ephemeral():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]


def stop_own_child(proc):
    if proc.poll() is None:
        proc.terminate()
        proc.wait(8)


@contextlib.contextmanager
def server_fixture(script):
    user=getpass.getuser()
    assert re.fullmatch(r"[\w.-]+",user)
    # The temp dir sits under HOME so sshd can enforce StrictModes on the entire
    # authorized_keys path. No user SSH configuration, keys or history are read.
    with tempfile.TemporaryDirectory(prefix=".texview-ssh-",dir=Path.home()) as work,contextlib.ExitStack() as stack:
        root=Path(work)
        state=root/"state"
        env={**os.environ,"TEXVIEW_HOME":str(state)}
        local,remote,listener=ephemeral(),ephemeral(),ephemeral()
        assert len({local,remote,listener})==3
        command=shlex.join(["env","TEXVIEW_HOME="+str(state),"python3","-B",str(script),
                            "library","--organize","--ssh-session","--port",str(remote)])
        for name in ("host","guest"):
            subprocess.run(["/usr/bin/ssh-keygen","-q","-t","ed25519","-N","","-f",str(root/name)],
                           timeout=8,check=True)
        (root/"allowed").write_text(f'restrict,port-forwarding,permitopen="127.0.0.1:{remote}",command="{command}" '
                                    +(root/"guest.pub").read_text())
        (root/"known").write_text(f'[127.0.0.1]:{listener} '+(root/"host.pub").read_text())
        (root/"config").write_text(f"""ListenAddress 127.0.0.1
Port {listener}
PidFile {root}/pid
HostKey {root}/host
AllowUsers {user}
AuthenticationMethods publickey
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
UsePAM no
AuthorizedKeysFile {root}/allowed
AllowAgentForwarding no
AllowTcpForwarding local
PermitOpen 127.0.0.1:{remote}
AllowStreamLocalForwarding no
X11Forwarding no
PermitTTY no
MaxSessions 1
""")
        server=subprocess.Popen(["/usr/sbin/sshd","-D","-e","-f",str(root/"config")],
                                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        stack.callback(stop_own_child,server)
        time.sleep(.3)
        if server.poll() is not None:
            raise RuntimeError(server.stderr.read().decode()[:240])
        yield root,env,local,remote,listener,user,command,stack,server


def check(script):
    with server_fixture(script) as (root,env,local,remote,listener,user,command,stack,server):
        state=root/"state"
        options=["/usr/bin/ssh","-F","/dev/null","-p",str(listener),"-i",str(root/"guest"),
                 "-o","IdentitiesOnly=yes","-o","IdentityAgent=none","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
                 "-o","UserKnownHostsFile="+str(root/"known"),"-T","-o","ExitOnForwardFailure=yes","-o","ConnectTimeout=8",
                 "-o","ServerAliveInterval=15","-o","ServerAliveCountMax=3","-o","ControlPath=none","-o","ForwardAgent=no",
                 "-o","ForwardX11=no","-L",f"127.0.0.1:{local}:127.0.0.1:{remote}",user+"@127.0.0.1",command]
        def fetch(route,verb="GET",headers=None,body=None):
            conn=http.client.HTTPConnection("127.0.0.1",local,timeout=6)
            try:
                conn.request(verb,route,body=body,headers=headers or {})
                r=conn.getresponse()
                return r.status,dict(r.getheaders()),r.read()
            finally:
                conn.close()
        def connect():
            child=subprocess.Popen(options,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            stack.callback(stop_own_child,child)
            if not select.select([child.stdout],[],[],12)[0]:
                raise RuntimeError("SSH readiness timeout")
            line=child.stdout.readline().strip()
            if not line.startswith("TEXVIEW1 "):
                stop_own_child(child)
                stop_own_child(server)
                raise RuntimeError(child.stderr.read()[:240]+server.stderr.read().decode(errors="replace")[-400:])
            _,ident,ticket=line.split()
            assert re.fullmatch("[a-f0-9]{32}",ident)
            assert re.fullmatch("[A-Za-z0-9_-]{32}",ticket)
            status,headers,_=fetch("/api/state","HEAD")
            assert status==401 and headers["X-Texview-Instance"]==ident
            status,headers,body=fetch("/?ticket="+ticket)
            assert status==200 and b"/static/library.js" in body
            assert fetch("/?ticket="+ticket)[0]==401
            auth={"Cookie":headers["Set-Cookie"].split(";")[0]}
            return child,auth
        def disconnect(child):
            child.stdin.close()
            assert child.wait(10)==0
            with socket.socket() as sock:
                assert sock.connect_ex(("127.0.0.1",remote))!=0
        child,auth=connect()
        def shelf():
            return json.loads(fetch("/api/library",headers=auth)[2])
        assert shelf()["items"]==[] and not state.exists()
        for name in ("alpha","beta"):
            src=root/(name+".pdf")
            src.write_bytes(paged_pdf([name,"Summary"]))
            result=subprocess.check_output(["python3","-B",script,"add",src,"--json"],env=env,timeout=10)
            assert json.loads(result)["created"]
        until(lambda:len(shelf()["items"])==2 and all(x["pdf"] for x in shelf()["items"]))
        assert shelf()["organize"]
        project,=shelf()["projects"]
        info=json.loads(fetch("/api/project?"+urlencode({"id":project["id"]}),headers=auth)[2])
        assert len(info["items"])==2 and info["project"]["pdfs"]==2 and not info["assets"]
        item=shelf()["items"][0]
        data=fetch("/api/download?"+urlencode({"p":item["id"],"v":item["v"]}),headers=auth)
        assert data[0]==200 and (root/"alpha.pdf").read_bytes()==data[2]
        response=fetch("/api/library","POST",{**auth,"X-Texview-CSRF":shelf()["csrf"],"Content-Type":"application/json"},
                       json.dumps({"action":"archive","ids":[item["id"]]}))
        assert response[0]==200
        disconnect(child)
        child,auth=connect()
        assert [x["archived"] for x in shelf()["items"]]==[True,False]
        assert shelf()["projects"][0]["id"]==project["id"]
        response=fetch("/api/library","POST",{**auth,"X-Texview-CSRF":shelf()["csrf"],"Content-Type":"application/json"},
                       json.dumps({"scope":"project","action":"archive","ids":[project["id"]]}))
        assert response[0]==200 and all(x["archived"] for x in shelf()["items"])
        disconnect(child)
        print("PASS · 2 OpenSSH sessions, one-time ticket, hot registration, byte-identical PDF, archive across reconnect, clean EOF.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script",type=Path,default=ROOT/"scripts/texview.py")
    check(parser.parse_args().script.resolve(strict=True))
