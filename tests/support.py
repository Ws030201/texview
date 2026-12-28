"""Exercise the actual BaseHTTPRequestHandler, including HEAD, without a LAN port."""
import http.client
import json
import socket
import threading
import types
from pathlib import Path
import texview as tv


class Browser:
    def __init__(self, app):
        self.app = app
        self.cookie = ""
        self.csrf = ""

    def request(self, path, method="GET", body=None, headers=None, raw=None):
        headers = dict(headers or {})
        headers.setdefault("Host", "localhost:8766")
        if self.cookie:
            headers.setdefault("Cookie", self.cookie)
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        else:
            data = b""
        if data:
            headers["Content-Length"] = str(len(data))
        if self.csrf and method == "POST":
            headers.setdefault("X-Texview-CSRF", self.csrf)
        request = f"{method} {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k,v in headers.items())
        server = types.SimpleNamespace(app=self.app)
        import io
        class MemoryClient:
            def __init__(self):
                self.input=io.BytesIO(raw or (request.encode()+b"\r\n"+data))
                self.output=io.BytesIO()
            def makefile(self,*args,**kwargs): return self.input
            def settimeout(self,*args): pass
            def sendall(self,data): self.output.write(data)
        conn=MemoryClient()
        tv.H(conn,("127.0.0.1",1),server)
        reply=types.SimpleNamespace(makefile=lambda *a,**k:io.BytesIO(conn.output.getvalue()))
        response=http.client.HTTPResponse(reply,method=method)
        response.begin()
        result=response.read()
        response.close()
        if response.getheader("Set-Cookie"):
            self.cookie=response.getheader("Set-Cookie").split(";")[0]
        return response.status,dict(response.headers),result

    def get(self,path):
        status,_,data=self.request(path)
        if status!=200:
            raise AssertionError((status,path,data[:250]))
        return json.loads(data)

    def login(self,token):
        status,_,data=self.request("/api/login","POST",{"token":token})
        if status!=200:
            raise AssertionError((status,data))
        self.csrf=self.get("/api/state")["csrf"]


def application(*roots, extra=()):
    args=tv.options(["serve", *map(str,roots), "--token","read", "--admin-token","admin", *extra])
    a=tv.App(args)
    a.scan()
    return a


def manuscript(root, name="main.tex", content="Hello"):
    p = Path(root) / name
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text("\\documentclass{article}\n\\begin{document}\n"+content+"\n\\end{document}\n")
    return p
