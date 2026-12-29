"""Main-document discovery, input dependencies and atomic index generations."""

from __future__ import annotations

import dataclasses
import itertools
import os
import threading
from pathlib import Path

from . import files
from .files import (
    SCAN_LIMIT,
    TEXT,
    Problem,
    file_info,
    open_local,
    valid_external_pdf,
    version,
)
from .tex import inspect_tex, is_main_tex, paper_inputs
from .word import WORD_ERRORS, word_figures


@dataclasses.dataclass(frozen=True)
class Paper:
    """One manuscript and an optional explicit output path, relative to this project."""

    main: str
    pdf: str = ""


def discover_word(root, paper, cache, watched):
    data = discover(root, paper=Paper("", paper.pdf), watched=watched)
    info = file_info(root, paper.main)
    if watched is not None:
        watched[paper.main] = info and info["v"]
    if info:
        cache = {} if cache is None else cache
        if cache.get("word") != info["v"]:
            try:
                cache["contents"] = word_figures(root, paper.main, info["v"])
            except WORD_ERRORS:
                cache["contents"] = ([], info["ns"], True)
            cache["word"] = info["v"]
        figures, stamp, partial = cache["contents"]
        pdf = next(iter(data["pdfs"]), None)
        data["mains"] = [
            {
                **info,
                "pdf": pdf and paper.pdf,
                "pdf_v": pdf and pdf["v"],
                "input_ns": stamp,
                "figures": figures,
                "stale": bool(pdf and stamp > pdf["ns"]),
                "partialFigures": partial,
            }
        ]
    return data


def discover(
    root: Path, *, cache=None, directories=None, limit=None, pinned=(), paper=None, watched=None
) -> dict:
    """One bounded index pass. In preview mode, follow just the selected paper."""
    root = root.absolute()
    if paper and paper.main.lower().endswith(".docx"):
        return discover_word(root, paper, cache, watched)
    mains, pdfs, docs, sources = [], [], [], []
    seen, by_name, direct, tex = set(), {}, {}, {}
    budget = [SCAN_LIMIT if limit is None else limit]
    lookups = [SCAN_LIMIT]
    cache = cache if cache is not None else {}

    def add(rel, entry=None):
        if not rel or rel in seen:
            return
        seen.add(rel)
        ext = os.path.splitext(rel)[1].lower()
        if ext not in TEXT and ext != ".pdf":
            return
        item = file_info(root, rel, entry=entry)
        if watched is not None and paper and not item:
            watched[rel] = None
        if not item:
            return
        if ext == ".tex":
            sources.append(item)
            tex[rel] = item
            prev = cache.get(rel)
            if prev is None or prev[0] != item["v"]:
                cache[rel] = (item["v"], *inspect_tex(root, rel))
            if cache[rel][1] and (not paper or paper.main == rel):
                mains.append(item.copy())
        elif ext == ".pdf":
            pdfs.append(item)
            direct[rel] = item
            stem = Path(rel).stem
            if stem not in by_name or (item["ns"], rel) > (
                by_name[stem]["ns"],
                by_name[stem]["path"],
            ):
                by_name[stem] = item
        else:
            docs.append(item)

    def source(rel):
        if paper and rel not in seen and budget[0] > 0:
            budget[0] -= 1
            add(rel)
        return rel in tex

    if paper:
        add(paper.main)
        if paper.pdf:
            add(paper.pdf)
        elif paper.main:
            same = Path(paper.main).with_suffix(".pdf")
            add(same.as_posix())
            if not pdfs:
                # A first build can appear later. Observe directories, not every data file.
                for rel, entry in files.walk(
                    root, budget=budget, directories=directories, with_entry=True
                ):
                    if entry.name == same.name:
                        add(rel, entry)
    else:
        for rel in pinned:
            add(rel)
        for rel, entry in files.walk(root, budget=budget, directories=directories, with_entry=True):
            add(rel, entry)
    declared = {Path(x["path"]).with_suffix(".pdf").as_posix() for x in mains}
    for item in mains:
        p = Path(item["path"])
        same = p.with_suffix(".pdf").as_posix()
        if not paper and same not in direct and budget[0] < 0:
            add(same)
        pdf = (
            direct.get(paper.pdf)
            if paper and paper.pdf
            else direct.get(same) or by_name.get(p.stem)
        )
        used, figures, limited = paper_inputs(root, item["path"], cache, source, watched, lookups)
        modified = max(tex[n]["ns"] for n in used)
        modified = max([modified] + [fig.get("ns", 0) for fig in figures])
        if limited:
            item["partialFigures"] = True
        if paper and not paper.pdf and pdf and pdf["path"] != same:
            # Never silently share a sibling manuscript, a figure or an arbitrary duplicate.
            sibling = Path(pdf["path"]).with_suffix(".tex").as_posix()
            if watched is not None:
                watched[sibling] = (file_info(root, sibling) or {}).get("v")
            if (
                len(pdfs) > 1
                or any(f["path"] == pdf["path"] for f in figures)
                or is_main_tex(root / sibling, root)
            ):
                item["ambiguous"] = True
                pdf = None
        item.update(
            pdf=pdf["path"] if pdf else None,
            pdf_v=pdf["v"] if pdf else None,
            stale=bool(pdf and pdf["ns"] < modified),
            input_ns=modified,
            figures=figures,
        )
        if pdf and pdf["path"] != same and pdf["path"] in declared:
            item["ambiguous"] = True
    if paper and paper.main:
        selected = {m["pdf"] for m in mains}
        if watched is not None:
            for x in pdfs:
                if x["path"] not in selected:
                    watched[x["path"]] = x["v"]
        pdfs = [x for x in pdfs if x["path"] in selected]
    pending = False
    if paper and pdfs:
        output = pdfs[0]
        try:
            with open_local(root, output["path"], allowed={".pdf"}) as stream:
                st = os.fstat(stream.fileno())
                pending = version(st) != output["v"] or not valid_external_pdf(stream, st.st_size)
        except (OSError, Problem):
            pending = True
        if pending:
            if watched is not None:
                watched[output["path"]] = output["v"]
            pdfs = []
            for m in mains:
                m.update(pdf=None, pdf_v=None, stale=False)
    for key in cache.keys() - set(tex):
        del cache[key]

    def ordered(seq):
        return sorted(seq, key=lambda x: (-x["ns"], x["path"]))

    return {
        "mains": ordered(mains),
        "pdfs": ordered(pdfs),
        "docs": ordered(docs),
        "sources": ordered(sources),
        "partial": budget[0] < 0,
        **({"pendingPdf": pending} if paper else {}),
    }


class Index:
    """Readers get the last complete generation, never a partial scan or a scan lock."""

    def __init__(self, root, pinned=(), config=None, paper=None):
        self.paper = paper
        self.watched = {}
        self.root = root.absolute()
        self.config = config
        self.pinned = pinned
        self.cache = {}
        self.watch = None
        self.dirty = threading.Event()
        self.dirty.set()
        self.lock = threading.Lock()
        self.data = {"mains": [], "pdfs": [], "docs": [], "sources": [], "scanning": True}
        self.rev = 0
        self.mains = set()

    def stale(self):
        return self.dirty.is_set() or self.watch is None or self.watch.changed()

    def update(self):
        if not self.lock.acquire(False):
            return
        try:
            if not self.stale():
                return
            self.dirty.clear()
            dirs, watched = {}, {}
            data = discover(
                self.root,
                cache=self.cache,
                directories=dirs,
                pinned=self.pinned,
                paper=self.paper,
                watched=watched,
            )
            self.watched = watched
            indexed = (
                (item["path"], item["v"])
                for kind in ("pdfs", "docs", "sources")
                for item in data[kind]
            )
            self.watch = files.FileWatch(self.root, dirs, itertools.chain(watched.items(), indexed))
            if not self.paper and self.root not in dirs:
                # Retry inaccessible roots even if no directory could be watched.
                self.dirty.set()
            if self.config and not self.paper:
                if self.config.main:
                    data["mains"] = [m for m in data["mains"] if m["path"] == self.config.main]
                if self.config.output_dir:
                    pdfs = {item["path"]: item for item in data["pdfs"]}
                    for m in data["mains"]:
                        preferred = pdfs.get(self.config.output(m["path"]))
                        if preferred:
                            m.update(
                                pdf=preferred["path"],
                                pdf_v=preferred["v"],
                                stale=preferred["ns"] < m["input_ns"],
                                ambiguous=False,
                            )
            if data != self.data:
                self.mains = {m["path"] for m in data["mains"]}
                self.data = data
                self.rev += 1
        finally:
            self.lock.release()
