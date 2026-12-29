"""HTTP handling, browser capabilities and versioned resource responses."""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
from html import escape
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

from . import STATIC
from .assets import open_figure, project_text, strict_project_file
from .downloads import attachment, library_bundle, portable_name
from .files import FIGURE_MIME, MIMES, TEXT, Problem, open_local, relative_parts, safe, version
from .history import history_ref, list_history
from .latex import BuildLog, external_log
from .qr import qr_matrix
from .versions import recent_commits, source_diff
from .word import word_picture

CSP = (
    "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data: blob:; "
    "worker-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
    "object-src 'none'; form-action 'self'"
)


def byte_range(header, size):
    """Return a single closed interval. Ignore multipart requests per RFC 9110."""
    if not header or not header.startswith("bytes=") or "," in header:
        return None
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", header.strip())
    if not match or not any(match.groups()) or size == 0:
        raise Problem(416, "Range 无效")
    left, right = match.groups()
    if left:
        start, end = int(left), min(size - 1, int(right) if right else size - 1)
    else:
        start, end = max(0, size - int(right)), size - 1
    if start >= size or start > end:
        raise Problem(416, "Range 无效")
    return start, end


def clean_query(query):
    try:
        values = parse_qs(query, keep_blank_values=True, max_num_fields=40, errors="strict")
        if any(len(entries) != 1 for entries in values.values()):
            raise Problem(400, "请勿重复指定请求参数")
        return values
    except (ValueError, UnicodeError) as e:
        raise Problem(400, "请求参数无效") from e


class H(BaseHTTPRequestHandler):
    server_version = "texview/3"
    sys_version = ""
    timeout = 20

    @property
    def app(self):
        return self.server.app

    def log_message(self, fmt, *a):
        if self.app.args.verbose:
            path = getattr(self, "path", "").split("?")[0]
            print(
                f"{self.address_string()} {getattr(self, 'command', '?')} {ascii(path)} "
                f"{getattr(self, 'status', '-')}",
                file=sys.stderr,
                flush=True,
            )

    def send_head(self, code, length, ctype, headers=None, cache="no-store"):
        self.status = code
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", cache)
        policy = CSP
        if getattr(self, "login_nonce", None):
            policy = (
                f"default-src 'none'; script-src 'nonce-{self.login_nonce}'; "
                f"style-src 'nonce-{self.login_nonce}'; img-src data:; connect-src 'self'; "
                "frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
            )
        self.send_header("Content-Security-Policy", policy)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Texview-Instance", self.app.identity)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if getattr(self, "new_cookie", None):
            self.send_header("Set-Cookie", self.new_cookie)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def send(self, code, body=b"", ctype="text/plain; charset=utf-8", headers=None):
        self.send_head(code, len(body), ctype, headers)
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        self.send(code, b"HTTP error")

    def js(self, obj, code=200):
        self.send(
            code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8"
        )

    def file(self, fp, ctype, *, static=False, want_version=None, status=200, download=None):
        with fp:
            st = os.fstat(fp.fileno())
            size, start, end = st.st_size, 0, st.st_size - 1
            current = version(st)
            etag = '"' + current + '"'
            cache = "private, no-cache" if static else "no-store"
            headers = {"ETag": etag}
            if download:
                headers.update(attachment(download))
            if (want_version and current != want_version) or self.headers.get("If-Match") not in (
                None,
                "*",
                etag,
            ):
                return self.send(412, b"File has changed")
            if status == 200 and self.headers.get("If-None-Match") == etag:
                return self.send_head(304, size, ctype, headers, cache)
            if ctype in FIGURE_MIME.values():
                headers["Accept-Ranges"] = "bytes"
                if self.headers.get("If-Range", etag) == etag:
                    try:
                        interval = byte_range(self.headers.get("Range"), size)
                    except Problem:
                        return self.send(
                            416, headers={**headers, "Content-Range": f"bytes */{size}"}
                        )
                    if interval:
                        status = 206
                        start, end = interval
                        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
            length = end - start + 1
            self.send_head(status, length, ctype, headers, cache)
            if self.command == "HEAD":
                return
            fp.seek(start)
            while length:
                chunk = fp.read(min(128 * 1024, length))
                if not chunk:
                    break
                self.wfile.write(chunk)
                length -= len(chunk)

    def login_page(self, issue=""):
        self.login_nonce = secrets.token_urlsafe(24)
        with open_local(STATIC, "login.html") as page:
            template = page.read().decode("utf-8")
        if self.app.args.site:
            # Keep usable generic labels for other, already running processes
            # that share this template across an in-place skill upgrade.
            labels = dict(
                title="登录私人论文库",
                intro="输入访问口令，查看最新论文和图表。",
                hint="仅限局域网访问，请使用 texview 口令。",
            )
            if self.app.auth.organizer:
                labels["hint"] = "使用整理口令登录，还可收藏、改名和归档。论文原文件始终只读。"
            template = re.sub(
                r"<!--site:(\w+)-->[^<]*<!--/site-->", lambda m: escape(labels[m[1]]), template
            )
        body = (
            template.replace("{{nonce}}", self.login_nonce)
            .replace("{{issue}}", escape(issue))
            .encode()
        )
        return self.send(401, body, MIMES[".html"])

    def read_body(self, form=False):
        if self.headers.get("Transfer-Encoding"):
            raise Problem(400, "不支持该传输方式")
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > 16384:
            raise Problem(413, "请求过大")
        raw = self.rfile.read(length)
        if form:
            return {k: v[0] for k, v in clean_query(raw.decode()).items()}
        if not raw:
            return {}
        if self.headers.get_content_type() != "application/json":
            raise Problem(415, "需要 JSON")
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise Problem(400, "请求无效")
        return obj

    def check_origin(self):
        origin = self.headers.get("Origin")
        if origin and origin not in (
            "http://" + self.headers.get("Host", ""),
            "https://" + self.headers.get("Host", ""),
        ):
            raise Problem(403, "拒绝跨站操作")
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise Problem(403, "拒绝跨站操作")

    def route(self, method):
        if self.app.args.site:
            address, port = self.app.args.bind, self.app.args.port
            allowed = {f"{address}:{port}"}
            if port == 80:
                allowed.add(address)
            if (
                len(self.headers.get_all("Host", [])) != 1
                or self.headers.get("Host") not in allowed
            ):
                raise Problem(421, "请使用网站的局域网地址")
        if len(self.path) > 16384 or self.path.startswith("//"):
            raise Problem(404, "地址无效")
        u = urlsplit(self.path)
        if u.netloc or u.scheme:
            raise Problem(404, "地址无效")
        path, qs = unquote(u.path, errors="strict"), clean_query(u.query)

        def value(key):
            return qs.get(key, ("",))[0]

        if method == "POST":
            self.check_origin()
            if path == "/api/login":
                return self._login()

        self.session, self.new_cookie = self.app.auth.authenticate(self.headers, qs)
        if not self.session:
            if path == "/" and method == "GET":
                issue = (
                    "本次 SSH 登录票据已使用或已过期，请重新打开启动器。"
                    if "ticket" in qs
                    else "链接中的访问口令无效，请重新获取阅读链接。"
                    if "token" in qs
                    else ""
                )
                return self.login_page(issue)
            raise Problem(401, "需要有效的访问口令")
        if method == "GET" and path.startswith("/static/"):
            rel = path[len("/static/") :]
            ext = Path(rel).suffix.lower()
            return self.file(
                open_local(STATIC, rel), MIMES.get(ext, "application/octet-stream"), static=True
            )
        if self.app.library:
            self.app.sync_library(changes_only=True)
            if method == "GET" and path == "/api/state" and value("summary") == "1":
                return self.js({"h": self.app.state_hash(), "csrf": self.session.csrf})
        caps = self.app.capabilities(
            self.session, probe_tools=path in ("/api/state", "/api/latexdiff")
        )
        if method == "POST":
            return self._post(path, value, caps)
        if path == "/":
            page = "library.html" if caps["library"] and not value("p") else "index.html"
            return self.file(open_local(STATIC, page), MIMES[".html"])
        if path == "/api/projects":
            return self.js([p.name for p in self.app.snapshot()])
        if path == "/api/state":
            return self.js(
                {**self.app.reader_state(value("p")), "csrf": self.session.csrf, "caps": caps}
            )
        if path == "/api/files":
            return self.js(self.app.files(self.app.project(value("p")), caps["source"]))
        if path == "/api/figure":
            return self._figure(value, caps)
        if path in ("/api/log", "/api/history", "/api/version"):
            return self._history(path, value, caps)
        if path in ("/diff", "/api/diff", "/api/commits"):
            return self._diff(path, value, caps)
        match = re.fullmatch(r"/(f|src)/([^/]+)/(.+)", path)
        if match:
            return self._document(match, value, caps)
        if caps["library"]:
            return self._library(path, value, qs, caps)
        raise Problem(404, "地址不存在")

    def _login(self):
        form = self.headers.get_content_type() == "application/x-www-form-urlencoded"
        data = self.read_body(form)
        self.session, self.new_cookie = self.app.auth.authenticate(
            self.headers, {}, str(data.get("token", ""))
        )
        if not self.session:
            if form:
                return self.login_page("访问口令不正确，请重试。")
            raise Problem(401, "口令错误")
        if form:
            return self.send(303, headers={"Location": "/"})
        return self.js({"role": self.session.role})

    def _post(self, path, value, caps):
        bearer = self.headers.get("Authorization", "").startswith("Bearer ")
        if not bearer and not self.app.auth.equal(
            self.headers.get("X-Texview-CSRF"), self.session.csrf
        ):
            raise Problem(403, "请求校验失败")
        if path == "/api/logout":
            self.new_cookie = self.app.auth.logout(self.session)
            return self.js({"ok": True})
        if path == "/api/pair" and caps["pair"]:
            return self._pair()
        if path == "/api/library/access" and self.app.args.site:
            self.session, self.new_cookie = self.app.auth.switch_library_access(
                self.session, self.read_body()
            )
            return self.js({"role": self.session.role})
        if path == "/api/library" and caps["organize"]:
            return self.js(self.app.organize(self.read_body()))
        if not caps["admin"]:
            raise Problem(403, "需要管理权限")
        return self.manage(path, value, self.read_body(), caps)

    def _pair(self):
        # The advertised origin comes from the listener, never from a Host header.
        origin = getattr(self.app, "viewer_origin", "")
        if not origin:
            raise Problem(503, "暂时无法生成手机链接")
        location = self.read_body()
        page = location.get("page", 1)
        if type(page) is not int or not 1 <= page <= 20000:
            raise Problem(400, "页码无效")
        target = {"page": page}
        if "offset" in location:
            offset = location["offset"]
            if type(offset) is not int or not 0 <= offset <= 1000:
                raise Problem(400, "页内位置无效")
            target["offset"] = offset
        if "column" in location:
            if location["column"] not in ("left", "right"):
                raise Problem(400, "栏位无效")
            target["column"] = location["column"]
        if "figure" in location:
            (project,) = self.app.snapshot()
            ident = location["figure"]
            if not isinstance(ident, str) or not any(
                f["id"] == ident for m in project.index.data["mains"] for f in m.get("figures", ())
            ):
                raise Problem(404, "图表已更新，请重新打开")
            target["figure"] = ident
        ticket = self.app.auth.ticket()
        url = origin + "?" + urlencode({"ticket": ticket}) + "#" + urlencode(target)
        return self.js({"matrix": qr_matrix(url), "expires": 60, "page": page})

    def _library(self, path, value, qs, caps):
        if path == "/api/library":
            return self.js(
                {
                    **self.app.library_view(),
                    "csrf": self.session.csrf,
                    "organize": caps["organize"],
                    "site": self.app.args.site,
                    "canOrganize": bool(self.app.auth.organizer),
                }
            )
        if path == "/api/project":
            return self.js(self.app.library_view(value("id")))
        if path == "/api/project/file":
            folder, item = self.app.collection_asset(value("project"), value("id"))
            if value("v") and value("v") != item["v"]:
                raise Problem(412, "文件已更新，请刷新")
            if item["kind"] == "image":
                fp, mime = open_figure(folder.root, item, strict=True)
                return self.file(fp, mime, want_version=item["v"])
            with strict_project_file(folder.root, item["path"]) as stream:
                return self.js(project_text(stream, item))
        if path == "/api/download":
            p = self.app.project(value("p"))
            pdf = next(iter(p.index.data["pdfs"]), None)
            row = self.app.shelf.documents.get(p.name)
            if not pdf or not row:
                raise Problem(404, "论文暂不可下载")
            fp, mime = open_figure(p.root, {**pdf, "kind": "pdf"}, strict=p.discovered)
            return self.file(
                fp,
                mime,
                want_version=value("v") or pdf["v"],
                download=portable_name(row["name"]) + ".pdf",
            )
        if path in ("/api/bundle", "/api/bundle/plan"):
            return self._bundle(path, value, qs)
        raise Problem(404, "地址不存在")

    def _bundle(self, path, value, qs):
        if not self.app.packing.acquire(False):
            raise Problem(429, "正在打包其他论文，请稍后重试")
        try:
            versions = value("v").split(",") if value("v") else []
            ids = value("ids").split(",") if value("ids") else []
            groups = value("projects").split(",") if "projects" in qs else None
            preview = path == "/api/bundle/plan"
            result = library_bundle(
                self.app,
                ids,
                versions,
                value("mode") or "figures",
                groups=groups,
                preview=preview,
                expected=value("expected") if "expected" in qs else None,
            )
            if preview:
                return self.js(result)
            stream, name = result
            with stream, stream.getbuffer() as data:
                return self.send(200, data, "application/zip", attachment(name))
        finally:
            self.app.packing.release()

    def _figure(self, value, caps):
        if not (caps["source"] or caps["preview"]):
            raise Problem(403, "此链接仅分享 PDF")
        p = self.app.project(value("p"))
        main = next((m for m in p.index.data["mains"] if m["path"] == value("m")), None)
        asset = (
            next((f for f in main.get("figures", ()) if f["id"] == value("id")), None)
            if main
            else None
        )
        if not asset:
            raise Problem(404, "找不到对应插图")
        if value("v") and value("v") != asset.get("v"):
            raise Problem(412, "插图已更新")
        if "_word" in asset:
            data, mime = word_picture(p.root, asset)
            return self.send(200, data, mime)
        fp, mime = open_figure(p.root, asset)
        return self.file(fp, mime, want_version=asset.get("v"))

    def _history(self, path, value, caps):
        p = self.app.project(value("p"))
        rel = value("m")
        if rel and not safe(p.root, rel):
            raise Problem(404, "文稿不存在")
        if path == "/api/log":
            if not caps["source"]:
                raise Problem(403, "当前链接仅分享 PDF")
            with p.lock:
                state = p.builds.get(rel, {})
                stream = p.logs.get(rel)
            if not state and stream is None:
                state, stream = external_log(p, rel) or ({}, None)
            offset = int(value("offset") or "0") if value("id") == state.get("id") else 0
            return self.js({**state, **(stream or BuildLog()).tail(offset)})
        if p.paper:
            if not rel or rel != (p.paper.main or p.paper.pdf):
                raise Problem(404, "文稿不存在")
            if not self.app.args.track_pdf:
                if path == "/api/history":
                    return self.js([])
                raise Problem(404, "未共享历史快照")
        if path == "/api/history":
            return self.js(list_history(p, rel))
        prefix = history_ref(p, rel, value("id"))
        return self.file(
            open_local(p.root, prefix + ".pdf", internal=True),
            MIMES[".pdf"],
            want_version=value("v"),
        )

    def _document(self, match, value, caps):
        kind, name, rel = match.groups()
        p = self.app.project(name)
        if kind == "f" and Path(rel).suffix.lower() == ".pdf":
            if p.paper:
                item = next((x for x in p.index.data["pdfs"] if x["path"] == rel), None)
                if not item:
                    raise Problem(404, "文稿不存在")
                fp, mime = open_figure(p.root, {**item, "kind": "pdf"}, strict=p.discovered)
                return self.file(fp, mime, want_version=value("v") or item["v"])
            return self.file(
                open_local(p.root, rel, allowed={".pdf"}),
                MIMES[".pdf"],
                want_version=value("v"),
            )
        if not caps["source"]:
            raise Problem(403, "当前链接仅分享 PDF")
        return self.file(open_local(p.root, rel, allowed=TEXT), "text/plain; charset=utf-8")

    def _diff(self, path, value, caps):
        if not caps["source"]:
            raise Problem(403, "当前链接仅分享 PDF")
        p = self.app.project(value("p"))
        if path == "/api/commits":
            return self.js(recent_commits(p, int(value("offset") or "0")))
        a, b = value("a"), value("b")
        if not a or not b:
            raise Problem(400, "请选择两个文本文件")
        left, right = value("left") or "work", value("right") or "work"
        if path == "/diff":
            for ref, rel in ((left, a), (right, b)):
                relative_parts(rel)
                if ref == "work":
                    open_local(p.root, rel, allowed=TEXT).close()
            return self.file(open_local(STATIC, "index.html"), MIMES[".html"])
        return self.js(source_diff(p, value("m"), a, b, left, right))

    def manage(self, path, value, body, caps):
        if path == "/api/projects" and caps["manage"]:
            return self.js(self.app.modify_projects(body))
        if path == "/api/latexdiff" and caps["latexdiff"]:
            if not all(isinstance(body.get(k), str) for k in ("p", "m", "a", "b", "left", "right")):
                raise Problem(400, "请选择两个 TeX 源码版本")
            p = self.app.project(body["p"])
            for k in ("a", "b"):
                relative_parts(body[k])
            return self.js({"status": self.app.scheduler.submit(p, body["m"], revision=body)}, 202)
        if path == "/api/build" and caps["build"]:
            p = self.app.project(body.get("p", value("p")))
            rel = body.get("m", value("m"))
            return self.js({"ok": True, "status": self.app.scheduler.submit(p, rel)}, 202)
        raise Problem(403, "此功能尚未启用")

    def dispatch(self, method):
        self.new_cookie = None
        try:
            self.route(method)
        except Problem as e:
            self.js({"error": str(e)}, e.status)
        except (ValueError, UnicodeError, RecursionError):
            self.js({"error": "请求参数无效"}, 400)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except OSError:
            self.js({"error": "文件读取失败"}, 404)

    def do_GET(self):
        self.dispatch("GET")

    def do_HEAD(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")
