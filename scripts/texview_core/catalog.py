"""Explicit publication grants, grouping and atomic library operations."""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import time
from pathlib import Path

from .files import Problem, directory_fd, open_local, relative_parts, safe, version
from .latex import BuildConfig
from .manuscripts import Paper
from .project import Project, choose_paper, preview_status
from .settings import management_home, read_site

LIBRARY_FILE = "library.json"
LIBRARY_LIMIT = 300
LIBRARY_COMMANDS = ("add", "projects", "archive", "restore", "star", "unstar", "remove")
LIBRARY_BYTES = 4 * 1024**2


def library_title(value):
    if (
        not isinstance(value, str)
        or not 1 <= len(value.strip()) <= 120
        or re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", value)
    ):
        raise Problem(400, "项目名称需要 1 至 120 个可见字符")
    return value.strip()


def library_ids(ids):
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= LIBRARY_LIMIT
        or not all(isinstance(i, str) and re.fullmatch("[0-9a-f]{20}", i) for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise Problem(400, "请先选择有效的项目")
    return ids


def root_identity(root):
    if root in (Path(root.anchor), Path.home().resolve()) or not root.is_absolute():
        raise ValueError("请选择具体的论文目录")
    with directory_fd(root) as fd:
        st = os.fstat(fd)
        return [st.st_dev, st.st_ino]


def group_id(row):
    """Stable across edits and registration order, invalidated on root replacement."""
    scope = json.dumps([row["root"], row["identity"]], ensure_ascii=True)
    return hashlib.sha256(("project\0" + scope).encode()).hexdigest()[:20]


def group_link(ident):
    return "/#project=" + ident


def project_membership(rows):
    """Group nested publications without granting discovery of their parent directory.

    A registered parent manuscript groups its pinned translations and supplements.
    Explicit directory grants always start distinct projects. Never infer a shared
    parent simply because two sibling projects have similar names.
    """
    roots = {}
    grants = {}
    for row in rows.values():
        root = Path(row["root"])
        gid = group_id(row)
        roots.setdefault(root, set()).add(gid)
        if row.get("directory"):
            grants[root] = gid
    ids = {}
    for ident, row in rows.items():
        gid = group_id(row)
        root = Path(row["root"])
        if root not in grants:
            for ancestor in root.parents:
                if ancestor in grants:
                    gid = grants[ancestor]
                    break
                if ancestor in roots and len(roots[ancestor]) == 1:
                    gid = next(iter(roots[ancestor]))
        ids[ident] = gid
    return ids


def default_project_title(parent, values):
    if len(values) == 1:
        return parent["name"]
    # A shared title from an actual display name is more useful than a generic
    # version directory. Require all outputs to support the same prefix.
    stems = [Path(v["pdf"] or v["main"]).stem.casefold() for v in values]
    for row in values:
        name = re.split(r"[\s(（·|]", row["name"], maxsplit=1)[0]
        if len(name) >= 3 and all(s.startswith(name.casefold()) for s in stems):
            return name
    return Path(parent["root"]).name[:120]


def grouped_catalog(rows):
    """Compute the directory layer without rewriting a v1 personal library."""
    members = {}
    for ident, gid in project_membership(rows).items():
        members.setdefault(gid, {})[ident] = rows[ident]
    result = {}
    for gid, entries in members.items():
        # A child may have been pinned before its parent was added.
        ordered = sorted(entries, key=lambda i: group_id(entries[i]) != gid)
        values = [entries[i] for i in ordered]
        marker = next((ident for ident, row in entries.items() if row.get("directory")), None)
        first = entries[marker] if marker else values[0]
        name = next(
            (
                row["project_name"]
                for row in values
                if row.get("project_name") and group_id(row) == gid
            ),
            None,
        )
        if not name:
            name = entries[marker]["name"] if marker else default_project_title(first, values)
        if name == "论文简称":
            name = Path(first["pdf"] or first["main"]).stem or Path(first["root"]).name[:120]
        result[gid] = {
            "id": gid,
            "href": group_link(gid),
            "name": name,
            "members": ordered,
            "directory": marker,
            "starred": any(v["starred"] for v in values),
            "archived": all(v["archived"] for v in values),
            "added": min(v["added"] for v in values),
        }
    return result


def select_for_library(args):
    """Select an explicit directory grant or pin just one manuscript."""
    path = Path(args.dirs[0]).expanduser().absolute()
    if args.project:
        if path.is_symlink() or not path.is_dir():
            raise ValueError("--project 请选择实际项目目录")
        root = path.resolve(strict=True)
        return {
            "root": str(root),
            "identity": root_identity(root),
            "main": "",
            "pdf": "",
            "directory": True,
            "name": library_title(args.name if args.name is not None else root.name[:120]),
        }
    main, pdf, doc = args.main, args.pdf, args.docx
    if path.is_file():
        if main or doc:
            raise ValueError("直接传入文稿时，无需再指定 --main 或 --docx")
        ext = path.suffix.lower()
        if ext == ".tex":
            main = path.name
        elif ext == ".docx":
            doc = path.name
        elif ext == ".pdf" and not pdf:
            pdf = path.name
        else:
            raise ValueError("请选择一份 .tex、.docx 或 .pdf 文件")
        path = path.parent
    root = path.resolve(strict=True)
    identity = root_identity(root)
    if main and doc:
        raise ValueError("请选择一份 TeX 或 Word 主稿")
    if doc:
        with open_local(root, doc, allowed={".docx"}) as stream:
            if stream.read(4) != b"PK\x03\x04":
                raise ValueError("Word 文稿格式异常")
        pdf = pdf or Path(doc).with_suffix(".pdf").as_posix()
    if pdf and not main:
        if Path(pdf).suffix.lower() != ".pdf" or not safe(root, pdf):
            raise ValueError("PDF 应为项目内的相对路径")
        if not doc or os.path.lexists(root / pdf):
            open_local(root, pdf, allowed={".pdf"}).close()
        paper = Paper(doc or "", pdf)
    else:
        args.main = main
        paper = choose_paper(root, BuildConfig.load(root, args), pdf)
    stem = Path(paper.main or paper.pdf).stem
    default = (
        root.name
        if stem.casefold() in {"main", "paper", "article", "manuscript", "draft"}
        else stem
    )
    return {
        "root": str(root),
        "identity": identity,
        "main": paper.main,
        "pdf": paper.pdf,
        "name": library_title(args.name if args.name is not None else default[:120]),
    }


class Library:
    """Atomic JSON replacement + flock on a stable sibling. Readers never create files."""

    def __init__(self):
        self.home = management_home()

    def stamp(self):
        """Invalidate on catalog replacement and on a change of its directory permissions."""
        try:
            with directory_fd(self.home) as parent:
                root = os.fstat(parent)
                st = os.stat(LIBRARY_FILE, dir_fd=parent, follow_symlinks=False)
                return root.st_dev, root.st_ino, root.st_uid, root.st_mode, version(st)
        except FileNotFoundError:
            return ""
        except OSError:
            return None

    def read(self):
        try:
            with directory_fd(self.home) as parent:
                owner = os.fstat(parent)
                if owner.st_uid != os.getuid() or owner.st_mode & 0o022:
                    raise ValueError("项目库目录需由当前用户所有，且其他用户不可写")
                fd = os.open(
                    LIBRARY_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent
                )
            with os.fdopen(fd, "rb") as fp:
                st = os.fstat(fd)
                if (
                    not stat.S_ISREG(st.st_mode)
                    or st.st_uid != os.getuid()
                    or st.st_mode & 0o077
                    or st.st_nlink != 1
                    or st.st_size > LIBRARY_BYTES
                ):
                    raise ValueError("请检查项目库大小和文件权限（需要 0600）")
                obj = json.loads(fp.read(LIBRARY_BYTES + 1))
        except FileNotFoundError:
            return {}
        try:
            rows = obj["projects"]
            if obj["version"] != 1 or not isinstance(rows, dict) or len(rows) > LIBRARY_LIMIT:
                raise ValueError
            for ident, row in rows.items():
                library_ids([ident])
                library_title(row["name"])
                if (
                    not isinstance(row["root"], str)
                    or not Path(row["root"]).is_absolute()
                    or not isinstance(row["identity"], list)
                    or len(row["identity"]) != 2
                    or not all(type(n) is int for n in row["identity"])
                    or not all(type(row[k]) is bool for k in ("starred", "archived"))
                    or type(row["added"]) is not int
                ):
                    raise ValueError
                main, pdf = row["main"], row["pdf"]
                if "project_name" in row:
                    library_title(row["project_name"])
                # Only an explicit, unambiguous directory grant may broaden access.
                if (
                    not isinstance(main, str)
                    or not isinstance(pdf, str)
                    or type(row.get("directory", False)) is not bool
                    or row.get("directory", False) == bool(main or pdf)
                ):
                    raise ValueError
                if main:
                    relative_parts(main)
                    if Path(main).suffix.lower() not in (".tex", ".docx"):
                        raise ValueError
                if pdf:
                    relative_parts(pdf)
                    if Path(pdf).suffix.lower() != ".pdf":
                        raise ValueError
        except (TypeError, KeyError, Problem, ValueError) as e:
            raise ValueError("项目库格式异常，未覆盖原文件") from e
        return rows

    @contextlib.contextmanager
    def edit(self):
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        with directory_fd(self.home) as parent:
            st = os.fstat(parent)
            if st.st_uid != os.getuid() or st.st_mode & 0o022:
                raise ValueError("请检查项目库目录权限")
            lock = os.open(
                "library.lock",
                os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                0o600,
                dir_fd=parent,
            )
            with os.fdopen(lock, "r+b") as mutex:
                st = os.fstat(lock)
                if st.st_uid != os.getuid() or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                    raise ValueError("项目库锁文件异常")
                fcntl.flock(mutex, fcntl.LOCK_EX)
                rows = self.read()
                before = json.dumps(rows, sort_keys=True)
                yield rows
                if before == json.dumps(rows, sort_keys=True):
                    return
                data = json.dumps(
                    {"version": 1, "projects": rows}, indent=2, ensure_ascii=False
                ).encode()
                if len(rows) > LIBRARY_LIMIT or len(data) > LIBRARY_BYTES:
                    raise ValueError("项目库已满，请先移除不再需要的条目")
                tmp = ".library-" + secrets.token_hex(10)
                fd = os.open(
                    tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent
                )
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(fd)
                    os.replace(tmp, LIBRARY_FILE, src_dir_fd=parent, dst_dir_fd=parent)
                    os.fsync(parent)
                finally:
                    with contextlib.suppress(FileNotFoundError):
                        os.unlink(tmp, dir_fd=parent)

    @staticmethod
    def _store(rows, item, args):
        """Complete all changes for one entry under the caller's single catalog lock."""

        def key(x):
            return x["root"], x["main"] or x["pdf"]

        existing = next((k for k, v in rows.items() if key(item) == key(v)), None)
        ident = existing or secrets.token_hex(10)
        old = rows.get(ident, {})
        if existing and args.name is None:
            item["name"] = old["name"]
        if existing and not (args.pdf or args.output_dir) and old["main"] and not item["pdf"]:
            item["pdf"] = old["pdf"]
        if root_identity(Path(item["root"])) != item["identity"]:
            raise ValueError("项目目录已更换，请重新检查")
        gid = group_id(item)
        group = [r for r in rows.values() if group_id(r) == gid]
        alias = next((r["project_name"] for r in group if r.get("project_name")), None)
        if args.project and args.name is not None:
            alias = item["name"]
            for row in group:
                row["project_name"] = alias
        if alias:
            item["project_name"] = alias
        rows[ident] = {
            **item,
            "starred": old.get("starred", any(v["starred"] for v in group)),
            "added": old.get("added", int(time.time())),
            "archived": False,
        }
        gid = project_membership(rows)[ident]
        return {
            "id": ident,
            "name": alias if args.project and alias else item["name"],
            "created": not existing,
            "project_id": gid,
            "project_href": group_link(gid),
            "restored": old.get("archived", False),
        }

    def register(self, args):
        item = select_for_library(args)
        # A directory and a named TeX/Word paper can be granted in one operation.
        # Validate both first so a typo never silently grants the wider directory.
        if args.project and (args.main or args.docx):
            selection = argparse.Namespace(**{**vars(args), "project": False, "name": None})
            paper = select_for_library(selection)
            if group_id(paper) != group_id(item):
                raise ValueError("项目目录已更换，请重新检查")
        else:
            selection, paper = args, item
        with self.edit() as rows:
            result = self._store(rows, item, args)
            doc = self._store(rows, paper, selection) if selection is not args else result
        if args.project and selection is args:
            return {
                **result,
                "href": result["project_href"],
                "status": "registered",
                "directory": True,
            }
        p = Project(
            doc["id"], Path(paper["root"]), selection, selected=Paper(paper["main"], paper["pdf"])
        )
        p.index.update()
        status = preview_status(p)
        href = "/?p=" + doc["id"]
        if args.project:
            return {
                **status,
                **result,
                "href": result["project_href"],
                "directory": True,
                "paper_id": doc["id"],
                "paper_href": href,
            }
        return {**status, **result, "href": href}

    def change(self, body, *, local=False):
        action, ids = body.get("action"), library_ids(body.get("ids"))
        choices = {
            "archive": ("archived", True),
            "restore": ("archived", False),
            "star": ("starred", True),
            "unstar": ("starred", False),
        }
        project = body.get("scope") == "project"
        if action == "rename" and len(ids) == 1:
            choices["rename"] = (
                "project_name" if project else "name",
                library_title(body.get("name")),
            )
        remove = local and action == "remove" and not project
        keys = {"action", "ids"}
        if project:
            keys.add("scope")
        if action == "rename":
            keys.add("name")
        if not isinstance(action, str) or not (remove or action in choices) or set(body) != keys:
            raise Problem(400, "项目库不支持此操作")
        with self.edit() as rows:
            index = grouped_catalog(rows) if project else rows
            if any(i not in index for i in ids):
                raise Problem(404, "项目已移除，请刷新")
            targets = [i for gid in ids for i in index[gid]["members"]] if project else ids
            for i in targets:
                if remove:
                    del rows[i]
                else:
                    field, val = choices[action]
                    if field != "project_name" or group_id(rows[i]) in ids:
                        rows[i][field] = val
        return {"ok": True, "action": action, "ids": ids}


def library_command(args):
    library = Library()
    if args.cmd == "add":
        result = library.register(args)
        # Return a stable address, never a login link. Registration still works
        # offline, including while the user's site is restarting.
        try:
            site, _ = read_site()
        except (ValueError, OSError):
            pass
        else:
            origin = f"http://{site['bind']}:{site['port']}"
            result["site_url"] = origin + "/"
            result["page_url"] = origin + result["href"]
            result["project_url"] = origin + result["project_href"]
            if result.get("paper_href"):
                result["paper_url"] = origin + result["paper_href"]
    elif args.cmd == "projects":
        rows = library.read()
        membership = project_membership(rows)
        result = (
            list(grouped_catalog(rows).values())
            if args.project
            else [
                {
                    "id": i,
                    **{k: x[k] for k in ("name", "main", "pdf", "archived", "starred")},
                    "directory": bool(x.get("directory")),
                    "project_id": membership[i],
                    "href": group_link(group_id(x)) if x.get("directory") else "/?p=" + i,
                }
                for i, x in rows.items()
            ]
        )
    else:
        body = {"action": args.cmd, "ids": args.dirs}
        if args.project:
            body["scope"] = "project"
        result = library.change(body, local=True)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif args.cmd == "add":
        print("已加入项目库 ·", result["name"], "·", result["status"], "·", result["id"])
        print("打开 texview 项目首页即可看到，当前已打开的页面会自动刷新。")
        if result.get("page_url"):
            print("项目地址" if args.project else "论文地址", result["page_url"])
    elif args.cmd == "projects":
        for item in result:
            print(
                item["id"],
                "已归档" if item["archived"] else "在读",
                item["name"],
                item.get("main") or item.get("pdf") or item["href"],
            )
        print(len(result), "个项目" if args.project else "条登记")
    else:
        print("已更新", len(result["ids"]), "条记录，论文文件未改动。")
    return 0
