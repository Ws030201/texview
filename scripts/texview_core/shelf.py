"""Assemble a read-only shelf from explicit grants and completed directory scans."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .assets import DirectoryIndex
from .catalog import grouped_catalog, root_identity
from .files import Problem
from .manuscripts import Paper
from .project import Project, preview_status


def current_roots(grants):
    """Validate each registered directory once, including temporarily unavailable ones."""
    identities = {}
    for row in grants.values():
        root = Path(row["root"])
        if root not in identities:
            try:
                identities[root] = root_identity(root)
            except (OSError, ValueError):
                identities[root] = None
    return identities


def directory_pdf(args, root, entry, previous):
    """Use the reader for a verified PDF, without a second tree walk or a new grant."""
    path = entry["path"]
    if previous and previous.discovered and previous.index.watched.get(path) == entry["v"]:
        return previous
    project = Project(entry["id"], root, args, selected=Paper("", path))
    project.discovered = True
    pdf = {k: entry[k] for k in ("path", "v", "size", "mtime", "ns")}
    pending = entry.get("pending", False)
    project.index.watched[path] = entry["v"]
    project.index.data = {
        "mains": [],
        "pdfs": [] if pending else [pdf],
        "sources": [],
        "docs": [],
        "partial": False,
        "pendingPdf": pending,
    }
    return project


@dataclass
class Shelf:
    """One generation published as a unit. The background scanner owns folder indexes."""

    stamp: object = field(default=None, compare=False)
    error: bool = False
    grants: dict = field(default_factory=dict)
    roots: dict = field(default_factory=dict)
    documents: dict = field(default_factory=dict)
    groups: dict = field(default_factory=dict)
    folders: dict[str, DirectoryIndex] = field(default_factory=dict)
    assets: dict = field(default_factory=dict)
    projects: dict[str, Project] = field(default_factory=dict)

    def refresh(self, library, args, *, changes_only=False, reindex=False):
        """Requests check the manifest. Background scans also check root identities.

        Re-read the stamp even after a slow directory walk so a revoked directory
        can never reappear from a scan which started before its removal.
        """
        stamp = library.stamp()
        unchanged = stamp is not None and stamp == self.stamp and not self.error
        if unchanged and changes_only:
            return self
        try:
            grants = self.grants if unchanged else library.read()
        except (OSError, ValueError, Problem, RecursionError):
            return Shelf(stamp=stamp, error=True)
        roots = current_roots(grants)
        if unchanged and not reindex and roots == self.roots:
            return self
        result = Shelf(stamp=stamp, grants=grants, roots=roots)
        result._assemble(args, self)
        return result

    def _assemble(self, args, previous):
        self.groups = grouped_catalog(self.grants)
        self.documents = {
            key: dict(row) for key, row in self.grants.items() if not row.get("directory")
        }
        directory_roots = {
            Path(row["root"]) for row in self.grants.values() if row.get("directory")
        }
        for gid, group in self.groups.items():
            members = group.pop("members")
            marker = group.pop("directory")
            group.update(
                directory=bool(marker),
                ids=[i for i in members if i != marker],
                available=False,
                scanning=False,
                partial=False,
            )
            first = self.grants[marker or members[0]]
            root = Path(first["root"])
            if self.roots[root] != first["identity"]:
                continue
            group["available"] = True
            taken = self._add_papers(args, previous, gid, root)
            if marker:
                exclude = frozenset(
                    p for p in directory_roots if p != root and p.is_relative_to(root)
                )
                self._add_folder(args, previous, gid, first, exclude, taken)

    def _add_papers(self, args, previous, gid, root):
        """An explicit publication takes precedence over loose files, including its figures."""
        taken = set()
        for ident in self.groups[gid]["ids"]:
            row = self.documents[ident]
            local = Path(row["root"])
            if self.roots[local] != row["identity"] or not local.is_relative_to(root):
                continue
            prefix = "" if local == root else local.relative_to(root).as_posix() + "/"
            row.update(groupId=gid, prefix=prefix)
            paper = Paper(row["main"], row["pdf"])
            project = previous.projects.get(ident)
            if (
                not project
                or project.discovered
                or project.root != local
                or project.paper != paper
                or previous.documents[ident]["identity"] != row["identity"]
            ):
                project = Project(ident, local, args, selected=paper)
            self.projects[ident] = project
            data = project.index.data
            taken.add(prefix + paper.pdf)
            taken.update(prefix + f["path"] for f in data["pdfs"])
            for main in data["mains"]:
                taken.update(
                    prefix + f["path"] for f in main.get("figures", ()) if "_word" not in f
                )
        return taken

    def _add_folder(self, args, previous, gid, grant, exclude, taken):
        group = self.groups[gid]
        folder = previous.folders.get(gid)
        if not folder or folder.exclude != exclude:
            folder = DirectoryIndex(gid, grant, exclude)
        self.folders[gid] = folder
        data = folder.data
        if data is None:
            group["scanning"] = True
            return
        group["partial"] = data["partial"]
        self.assets[gid] = {}
        for ident, entry in data["entries"].items():
            path = entry["path"]
            if path in taken or ident in self.documents:
                continue
            if entry["kind"] != "pdf":
                self.assets[gid][ident] = entry
                continue
            group["ids"].append(ident)
            self.documents[ident] = {
                **grant,
                "pdf": path,
                "name": Path(path).stem[:120],
                "groupId": gid,
            }
            self.projects[ident] = directory_pdf(
                args, folder.root, entry, previous.projects.get(ident)
            )

    def view(self, generation, detail=None):
        if self.error:
            raise Problem(503, "项目库暂不可读，请让 Agent 检查清单格式和权限")
        if detail is not None and detail not in self.groups:
            raise Problem(404, "项目不存在或已移除")
        items, groups, figures = [], [], []
        for gid, group in self.groups.items():
            if detail is not None and gid != detail:
                continue
            assets = list(self.assets.get(gid, {}).values())
            documents = []
            latest = max((f["mtime"] for f in assets), default=0)
            limited = group["partial"]
            for ident in group["ids"]:
                row = self.documents[ident]
                item = {k: row[k] for k in ("name", "starred", "archived", "added")}
                item.update(
                    id=ident,
                    main=row["main"],
                    pdf=None,
                    status="unavailable",
                    groupId=gid,
                    file=row["main"] or row["pdf"],
                    figures=0,
                    tables=0,
                    discovered=bool(row.get("directory")),
                    prefix=row.get("prefix", ""),
                )
                if item["name"] == "论文简称":
                    item["name"] = Path(row["pdf"] or row["main"]).stem
                p = self.projects.get(ident)
                if p:
                    index = p.index.data
                    item.update(preview_status(p, index))
                    pdf = next(iter(index["pdfs"]), None)
                    if pdf:
                        item.update(v=pdf["v"], size=pdf["size"])
                        latest = max(latest, pdf["mtime"])
                    item["docId"] = p.document_id(row["main"] or row["pdf"])
                    limited |= bool(index.get("partial") or item["partial_figures"])
                    for main in index["mains"]:
                        latest = max(latest, main["input_ns"] // 10**9)
                        if detail is not None:
                            for f in main.get("figures", ()):
                                entry = {
                                    k: v
                                    for k, v in f.items()
                                    if k not in {"source", "line", "_word"}
                                }
                                figures.append({**entry, "paper": ident, "main": main["path"]})
                documents.append(item)
            items.extend(documents)
            groups.append(
                {
                    **group,
                    "updated": latest,
                    "partial": limited,
                    "documents": len(documents),
                    "pdfs": sum(bool(d["pdf"]) for d in documents),
                    "figures": sum(d["figures"] for d in documents)
                    + sum(f["kind"] == "image" for f in assets),
                    "tables": sum(d["tables"] for d in documents),
                    "notes": sum(f["kind"] == "markdown" for f in assets),
                    "data": sum(f["kind"] == "csv" for f in assets),
                }
            )
        if detail is not None:
            return {
                "project": groups[0],
                "items": items,
                "figures": figures,
                "assets": assets,
                "h": generation,
            }
        return {"items": items, "projects": groups, "h": generation}
