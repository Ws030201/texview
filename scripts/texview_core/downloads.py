"""Version-checked PDF and ZIP downloads assembled in memory."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from .assets import PROJECT_FILE_LIMIT, DirectoryIndex, open_figure
from .catalog import library_ids
from .files import Problem, version
from .project import Project, preview_status
from .word import word_picture

# Downloads always use the same indexed publication and figures as the reader.
# A ZIP is bounded and assembled in memory so a mid-build change can be rejected
# before any response bytes leave the server, without writing a temporary file.
ZIP_LIMIT = 128 * 1024**2
ZIP_COUNT = 30


def portable_name(name):
    name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', "_", name).strip(" .")[:60].rstrip(" .") or "paper"
    return (
        "_" + name
        if re.match(r"(?i)^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", name)
        else name
    )


def attachment(name):
    return {
        "Content-Disposition": 'attachment; filename="texview'
        + Path(name).suffix
        + "\"; filename*=UTF-8''"
        + quote(name, safe="")
    }


@dataclass(frozen=True)
class _Entry:
    """Keep a public manifest row paired with its private source and version."""

    owner: Project | DirectoryIndex
    item: dict | bytes
    path: str
    kind: str
    ident: str

    @property
    def size(self):
        return len(self.item) if isinstance(self.item, bytes) else self.item["size"]

    @property
    def revision(self):
        if isinstance(self.item, bytes):
            return hashlib.sha256(self.item).hexdigest()
        return self.item["v"]

    def public(self):
        return {"path": self.path, "size": self.size, "kind": self.kind, "owner": self.ident}

    def write(self, archive):
        if isinstance(self.item, bytes):
            archive.writestr(self.path, self.item)
        elif "_word" in self.item:
            archive.writestr(self.path, word_picture(self.owner.root, self.item)[0])
        else:
            strict = isinstance(self.owner, DirectoryIndex) or self.owner.discovered
            fp, _ = open_figure(self.owner.root, self.item, strict=strict)
            with fp:
                if version(os.fstat(fp.fileno())) != self.revision:
                    raise Problem(412, "文件已更新，请刷新后重新下载")
                with archive.open(self.path, "w") as dest:
                    left = self.size
                    while left:
                        chunk = fp.read(min(256 * 1024, left))
                        if not chunk:
                            raise Problem(412, "文件写入中，请稍后下载")
                        dest.write(chunk)
                        left -= len(chunk)
                if version(os.fstat(fp.fileno())) != self.revision:
                    raise Problem(412, "文件已更新，请刷新后重新下载")


class _Bundle:
    def __init__(self, mode):
        self.mode = mode
        self.size = 0
        self.entries: list[_Entry] = []
        self.papers = []
        self.skipped = []
        self.partial = False

    def add(self, owner, item, path, kind, ident):
        entry = _Entry(owner, item, path, kind, ident)
        if self.size + entry.size > ZIP_LIMIT:
            raise Problem(413, "打包上限为 128 MB，请减少选择的项目或单独下载 PDF")
        self.size += entry.size
        self.entries.append(entry)

    def select_groups(self, shelf, groups):
        """Expand all selections from a single published shelf generation."""
        library_ids(groups)
        if len(groups) > ZIP_COUNT:
            raise Problem(400, "一次最多选择 30 个项目，请勿混合选择文稿")
        selected, extra = [], []
        for gid in groups:
            group = shelf.groups.get(gid)
            if not group or not group["available"]:
                raise Problem(404, "项目不可用，请刷新")
            self.partial |= bool(group["partial"] or group.get("scanning"))
            for ident in group["ids"]:
                project = shelf.projects.get(ident)
                if project and (pdfs := project.index.data["pdfs"]):
                    selected.append((ident, pdfs[0]["v"]))
                else:
                    self.skipped.append(shelf.documents[ident]["name"])
            if self.mode == "figures":
                for item in shelf.assets.get(gid, {}).values():
                    if item["kind"] == "image":
                        extra.append((gid, group["name"], item))
        if not selected and not extra:
            raise Problem(409, "所选项目暂无可下载的 PDF 或插图")
        if len(extra) > PROJECT_FILE_LIMIT:
            raise Problem(413, "独立插图过多，请减少选择的项目")
        return selected, extra

    def add_paper(self, app, ident, expected, number):
        project = app.project(ident)
        row = app.shelf.documents.get(ident)
        data = project.index.data
        pdf = next(iter(data["pdfs"]), None)
        if not row or not pdf:
            raise Problem(409, "所选论文中有暂时无法下载的 PDF")
        if expected is not None and expected != pdf["v"]:
            raise Problem(412, "论文已更新，请刷新后重试")
        title = portable_name(row["name"])
        prefix = (f"{number:02d}-" if number else "") + title
        figures = self.mode == "figures"
        base = prefix + "/" if figures else ""
        status = preview_status(project, data)
        self.partial |= bool(data.get("partial") or (figures and status["partial_figures"]))
        self.papers.append(
            {
                "id": ident,
                "name": row["name"],
                "pdf": row.get("prefix", "") + pdf["path"],
                "status": status["status"],
                "missing": status["missing_figures"] if figures else 0,
            }
        )
        self.add(
            project,
            {**pdf, "kind": "pdf"},
            base + (title if figures else prefix) + ".pdf",
            "paper",
            ident,
        )
        if figures:
            self.add_figures(project, ident, base, next(iter(data["mains"]), {}).get("figures", ()))

    def add_figures(self, project, ident, base, figures):
        entries = []
        for n, figure in enumerate(figures, 1):
            entry = {k: figure[k] for k in ("label", "caption", "kind") if k in figure}
            if figure["kind"] in ("image", "pdf"):
                file = Path(figure["path"])
                dest = f"figures/{n:03d}-" + portable_name(file.stem) + file.suffix.lower()
                self.add(project, figure, base + dest, "figure", ident)
                entry["file"] = dest
            entries.append(entry)
        if entries:
            captions = json.dumps(entries, indent=2, ensure_ascii=False).encode()
            index = "\n\n".join(
                f"{n:03d}  "
                + (entry.get("file") or "见论文正文")
                + "\n"
                + " · ".join(s for s in (entry.get("label"), entry.get("caption")) if s)
                for n, entry in enumerate(entries, 1)
            ).encode("utf-8-sig")
            self.add(project, captions, base + "captions.json", "index", ident)
            self.add(project, index, base + "图表目录.txt", "index", ident)

    def add_assets(self, app, extra):
        for n, (gid, name, item) in enumerate(extra, 1):
            folder, current = app.collection_asset(gid, item["id"])
            if current["v"] != item["v"]:
                raise Problem(412, "项目已更新，请刷新后重试")
            file = Path(item["path"])
            dest = (
                f"figures/{n:04d}-"
                + portable_name(name)
                + "-"
                + portable_name(file.stem)
                + file.suffix.lower()
            )
            self.add(folder, item, dest, "image", gid)

    def manifest(self, name, groups):
        plan = {
            "name": name + ("-figures" if self.mode == "figures" else "") + ".zip",
            "size": self.size,
            "papers": self.papers,
            "files": [entry.public() for entry in self.entries],
            "skipped": self.skipped,
            "partial": self.partial,
        }
        revisions = [entry.revision for entry in self.entries]
        fingerprint = json.dumps(
            [plan, groups, self.mode, revisions], sort_keys=True, separators=(",", ":")
        ).encode()
        plan["digest"] = hashlib.sha256(fingerprint).hexdigest()
        return plan

    def archive(self, app):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as archive:
            for entry in self.entries:
                entry.write(archive)

        # The CLI can revoke access while the ZIP is being assembled. Validate
        # every selected owner after the last read, including the first paper.
        app.sync_library(changes_only=True)
        for entry in self.entries:
            if isinstance(entry.owner, DirectoryIndex):
                folder, current = app.collection_asset(entry.ident, entry.item["id"])
                if folder is not entry.owner or current["v"] != entry.revision:
                    raise Problem(412, "项目已更新，请刷新后重试")
            elif entry.kind == "paper":
                if not entry.owner.active or app.project(entry.ident) is not entry.owner:
                    raise Problem(412, "项目已更换，请刷新后重试")
        return out


def library_bundle(app, ids, versions, mode, *, groups=None, preview=False, expected=None):
    """Resolve the same ordered, versioned file list for preview and download."""
    if mode not in ("pdf", "figures") or (versions and len(ids) != len(versions)):
        raise Problem(400, "下载参数无效")
    bundle = _Bundle(mode)
    if groups is not None:
        if ids or versions:
            raise Problem(400, "一次最多选择 30 个项目，请勿混合选择文稿")
        shelf = app.shelf
        selected, extra = bundle.select_groups(shelf, groups)
        name = (
            portable_name(shelf.groups[groups[0]]["name"])
            if len(groups) == 1
            else f"texview-{len(groups)}"
        )
    else:
        library_ids(ids)
        selected = list(zip(ids, versions or [None] * len(ids), strict=True))
        extra = []
    if len(selected) > ZIP_COUNT:
        raise Problem(413, f"一次最多打包 {ZIP_COUNT} 篇论文")
    for n, (ident, revision) in enumerate(selected, 1):
        bundle.add_paper(app, ident, revision, n if len(selected) > 1 else None)
    bundle.add_assets(app, extra)
    if groups is None:
        name = portable_name(bundle.papers[0]["name"]) if len(ids) == 1 else f"texview-{len(ids)}"
    plan = bundle.manifest(name, groups)
    if expected is not None and expected != plan["digest"]:
        raise Problem(412, "下载清单已变化，请重新核对后下载")
    if preview:
        return plan
    return bundle.archive(app), plan["name"]
