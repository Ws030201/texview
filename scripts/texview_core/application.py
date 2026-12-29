"""Service state, background scans and browser-visible snapshots."""

from __future__ import annotations

import dataclasses
import hashlib
import ipaddress
import json
import queue
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from .auth import Auth
from .catalog import Library, root_identity
from .files import Problem, safe
from .history import capture_pdf
from .installation import implementation_digest
from .latex import matching_log
from .project import Project
from .scheduler import BuildScheduler
from .shelf import Shelf


class App:
    def __init__(self, args):
        self.args = args
        self.identity = secrets.token_hex(16)
        self.auth = Auth(args.token, args.admin_token, args.port, args.organizer_token)
        self.lock = threading.RLock()
        self.projects = {}
        self.revision = 0
        self.stop_event = threading.Event()
        self.threads = []
        self.scheduler = BuildScheduler(self)
        self.captures = queue.Queue(64)
        self.library = Library() if args.cmd == "library" else None
        self.catalog_lock = threading.RLock()
        self.shelf = Shelf()
        self.packing = threading.BoundedSemaphore(1)
        if self.library:
            self.sync_library()
        for directory in args.dirs:
            self.add(directory)
        self.preview_key = ""
        if args.cmd == "preview":
            (project,) = self.snapshot()
            root = project.root.stat()
            fields = [
                str(project.root),
                root.st_dev,
                root.st_ino,
                dataclasses.asdict(project.paper),
                args.track_pdf,
                args.bind,
                args.port,
            ]
            # Keep the preferred browser origin stable when the software changes.
            # A running process must still match the full server implementation.
            scope = json.dumps(fields, sort_keys=True).encode()
            self.preview_seed = int.from_bytes(hashlib.sha256(scope).digest()[:4], "big")
            self.preview_key = hashlib.sha256(scope + implementation_digest()).hexdigest()

    def sync_library(self, changes_only=False, *, reindex=False):
        with self.catalog_lock:
            shelf = self.shelf.refresh(
                self.library, self.args, changes_only=changes_only, reindex=reindex
            )
            if shelf is self.shelf:
                return
            with self.lock:
                if shelf != self.shelf:
                    self.revision += 1
                self.shelf = shelf
                self.projects = shelf.projects

    def library_view(self, detail=None):
        # Capture state before rendering. An overlapping update triggers another poll.
        with self.lock:
            shelf, generation = self.shelf, self.state_hash()
        return shelf.view(generation, detail)

    def collection_asset(self, gid, ident):
        with self.lock:
            folder = self.shelf.folders.get(gid)
            item = self.shelf.assets.get(gid, {}).get(ident)
        if folder and item:
            try:
                if root_identity(folder.root) == folder.identity:
                    return folder, item
            except (ValueError, OSError):
                pass
        raise Problem(404, "项目文件不可用")

    def organize(self, body):
        try:
            result = self.library.change(body)
        except (OSError, ValueError, RecursionError) as e:
            raise Problem(503, "项目库写入失败，请检查权限和磁盘空间") from e
        self.sync_library()
        return result

    def add(self, directory, *, expected=None):
        root = Path(directory).expanduser().resolve(strict=True)
        if expected is not None and root != expected:
            raise Problem(403, "项目路径已更改，请重新选择目录")
        if not root.is_dir():
            raise ValueError(f"需要项目目录 {directory}")
        with self.lock:
            for n, p in self.projects.items():
                if p.root == root:
                    return n
            name = root.name if root.name and not root.name.startswith(".") else "project"
            name = re.sub(r"[\x00-\x1f/\\]", "_", name)
            while name in self.projects:
                name += "_"
            self.projects[name] = Project(name, root, self.args)
            self.revision += 1
            return name

    def modify_projects(self, body):
        action = body.get("action")
        if action == "add":
            root_id = body.get("root", 0)
            roots = self.args.allow_projects_under
            if type(root_id) is not int or not 0 <= root_id < len(roots):
                raise Problem(400, "无效的目录授权")
            root = roots[root_id]
            rel = body.get("path")
            target = safe(root, rel)
            if not target or target == root or not target.is_dir() or target != root / rel:
                raise Problem(403, "请使用授权目录内的实际子目录")
            name = self.add(target, expected=root / rel)
        elif action == "remove":
            name = body.get("p")
            with self.lock:
                p = self.project(name)
                self.scheduler.release(p)
                del self.projects[name]
                self.revision += 1
        else:
            raise Problem(400, "未知的项目操作")
        return {"ok": True, "p": name, "projects": [p.name for p in self.snapshot()]}

    def project(self, name):
        if not isinstance(name, str):
            raise Problem(400, "项目名无效")
        with self.lock:
            if name not in self.projects:
                raise Problem(404, "项目不存在")
            p = self.projects[name]
            row = self.shelf.documents.get(name)
        if row:
            try:
                if root_identity(p.root) != row["identity"]:
                    raise ValueError
            except (OSError, ValueError) as e:
                raise Problem(404, "项目目录已更换或不可用") from e
        return p

    def snapshot(self):
        with self.lock:
            return list(self.projects.values())

    def scan(self):
        if self.library:
            self.sync_library()
        changed = False
        for p in self.snapshot():
            if p.discovered:
                continue
            try:
                before = p.index.rev
                p.index.update()
                changed |= p.index.rev != before
                if not p.paper or self.args.track_pdf:
                    p.restore_archives()
            except (OSError, ValueError, Problem):
                p.index.dirty.set()
        if self.shelf.folders:
            # Never walk a directory in a request or hold the catalog lock during I/O.
            for directory in list(self.shelf.folders.values()):
                if self.stop_event.is_set():
                    return
                previous = directory.data
                directory.update()
                changed |= directory.data is not previous
            if changed:
                self.sync_library(reindex=True)

    def watch(self):
        while not self.stop_event.is_set():
            self.scan()
            if self.args.track_pdf:
                for p in self.snapshot():
                    p.observe_pdfs(self.captures)
            if self.args.build:
                for p in self.snapshot():
                    for rel in p.changes():
                        try:
                            self.scheduler.submit(p, rel, auto=True)
                        except Problem as e:
                            p.set_build(
                                rel, {"status": "failed", "error": str(e), "t": time.time()}
                            )
            self.stop_event.wait(0.6 if self.args.build else 1)

    def archive_worker(self):
        while not self.stop_event.is_set():
            try:
                p, subject, path, v = self.captures.get(timeout=0.2)
            except queue.Empty:
                continue
            key = None
            try:
                key = capture_pdf(p, subject, path, v, self.stop_event)
                status = "ready"
            except BlockingIOError:
                status = "waiting"
            except Problem as e:
                status = str(e)
            except (OSError, ValueError):
                status = "快照保存失败，请检查目录权限及磁盘空间"
            finally:
                self.captures.task_done()
            with p.lock:
                if p.tracked.get(subject) == (v, "saving"):
                    if key:
                        p.archives[subject] = (v, key)
                    p.tracked[subject] = (v, status)
                    p.rev += 1

    def start(self):
        if self.args.track_pdf:
            t = threading.Thread(target=self.archive_worker, daemon=True, name="texview-capture")
            self.threads.append(t)
            t.start()
        if self.args.build or self.args.allow_build_button or self.args.allow_latexdiff:
            self.scheduler.start()
        t = threading.Thread(target=self.watch, daemon=True, name="texview-index")
        self.threads.append(t)
        t.start()

    def close(self):
        self.stop_event.set()
        self.scheduler.close()
        for t in self.threads:
            t.join(timeout=3)

    def state_hash(self, projects=None):
        """Return a bounded change token even for a shelf with many documents."""
        with self.lock:
            scope = self.projects.values() if projects is None else projects
            revisions = "-".join(f"{p.index.rev}.{p.rev}" for p in scope)
            state = f"{self.identity}:{self.revision}:{revisions}"
        return hashlib.blake2s(state.encode(), digest_size=16).hexdigest()

    def reader_state(self, selected):
        with self.lock:
            if not (self.library and selected):
                return {"h": self.state_hash(), "projects": list(self.projects)}
            project = self.projects.get(selected)
            if not project:
                return {"h": self.identity, "projects": []}
            # A folder refresh can replace a discovered PDF without incrementing
            # its index revision. Ignore changes to other documents in the folder.
            row = self.shelf.documents[selected]
            fields = (
                self.identity,
                project.instance,
                project.index.rev,
                project.rev,
                row["name"],
                row["groupId"],
            )
        token = hashlib.blake2s(json.dumps(fields).encode(), digest_size=16).hexdigest()
        return {"h": token, "projects": [selected]}

    def capabilities(self, session, *, probe_tools=True):
        has_latexdiff = probe_tools and bool(shutil.which("latexdiff"))
        return {
            "preview": self.args.cmd in ("preview", "library"),
            "library": bool(self.library),
            "organize": bool(self.library and (self.args.organize or session.role == "organizer")),
            "pair": self.args.cmd == "preview"
            and not ipaddress.ip_address(self.args.bind).is_loopback,
            "source": session.role == "admin" or not self.args.pdf_only,
            "admin": session.role == "admin",
            "canLogin": bool(self.args.admin_token),
            "track": self.args.track_pdf,
            "auto": self.args.build,
            "build": session.role == "admin" and self.args.allow_build_button,
            "snapshot": self.args.snapshot_source,
            "manage": session.role == "admin" and bool(self.args.allow_projects_under),
            "roots": [p.name for p in self.args.allow_projects_under]
            if session.role == "admin"
            else [],
            "git": probe_tools and self.args.allow_git and bool(shutil.which("git")),
            "latexdiff": session.role == "admin" and self.args.allow_latexdiff and has_latexdiff,
            "hasLatexdiff": has_latexdiff,
        }

    def files(self, p, source):
        data = dict(p.index.data)
        by_path = {
            item["path"]: item
            for category in ("sources", "docs", "pdfs")
            for item in data[category]
        }
        data["projectId"] = p.uid
        if self.library:
            row = self.shelf.documents.get(p.name, {})
            data["name"] = row.get("name", "")
            if row:
                data["groupId"] = row["groupId"]
        with p.lock:
            archives, tracked = dict(p.archives), dict(p.tracked)
            data["partialHistory"] = p.partial_history

        def describe(item, v):
            row = dict(item)
            subject = item["path"]
            row["docId"] = p.document_id(subject)
            archive = archives.get(subject)
            if archive and archive[0] == v:
                row["archive"] = archive[1]
            elif self.args.track_pdf and archive:
                row["lastArchive"] = archive[1]
            if tracked.get(subject, (None,))[0] == v and v:
                row["tracking"] = tracked[subject][1]
            elif v and self.args.track_pdf and not row.get("archive"):
                if (item.get("pdf") and not item.get("ambiguous")) or (
                    not data["mains"] and not p.config.main and not data.get("partial")
                ):
                    row["tracking"] = "waiting"
            return row

        data["pdfs"] = [describe(x, x["v"]) for x in data["pdfs"]]
        data["mains"] = [describe(m, m["pdf_v"]) for m in data["mains"]]
        for main in data["mains"]:
            if not source:
                main["figures"] = (
                    [
                        {k: v for k, v in f.items() if k not in {"source", "line", "_word"}}
                        for f in main.get("figures", ())
                    ]
                    if p.paper
                    else []
                )
            if source and (log := matching_log(main, by_path)):
                main["externalLog"] = {
                    "path": log["path"],
                    "t": log["mtime"],
                    "stale": log["ns"] < main["input_ns"],
                }
            pdf = by_path.get(main["pdf"])
            with p.lock:
                deps = p.dependencies.get(main["path"], set())
            if pdf and any(by_path[path]["ns"] > pdf["ns"] for path in deps if path in by_path):
                main["stale"] = True
        if not source:
            data.update(docs=[], sources=[])
        hidden = {"diagnostics"} if source else {"diagnostics", "error"}
        with p.lock:
            data["builds"] = {
                rel: {k: v for k, v in state.items() if k not in hidden}
                for rel, state in p.builds.items()
            }
        data["git"] = (
            self.args.allow_git
            and (p.root / ".git").is_dir()
            and not (p.root / ".git").is_symlink()
        )
        return data
