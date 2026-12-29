#!/usr/bin/env python3
"""Measure a cold index, steady-state polling and a single-file edit on disposable projects."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SOURCE), str(SOURCE / "tests")]
from support import Browser

import texview as tv


def measure(action, rounds):
    samples = []
    for _ in range(rounds):
        start = time.perf_counter_ns()
        action()
        samples.append(time.perf_counter_ns() - start)
    return round(statistics.median(samples) / 1e6, 3)


def benchmark(base: Path, rounds: int):
    os.environ["TEXVIEW_HOME"] = str(base / "state")
    root = base / "sources"
    # Enough of a PDF header and trailer for the completeness check. Never served.
    pdf = b"%PDF-1.7\nxref\n0 1\ntrailer\n<<>>\nstartxref\n9\n%%EOF\n"
    for number in range(20):
        chapter = root / str(number)
        chapter.mkdir(parents=True)
        (chapter / "main.tex").write_text("\\documentclass{article}\n\\input{notes}\n")
        (chapter / "main.pdf").write_bytes(pdf)
        (chapter / "notes.tex").write_text("Chapter\n")
        for i in range(47):
            (chapter / f"{i}.md").write_text("Methods\n")
    index = tv.Index(root)
    stats = {"index_first_ms": measure(index.update, 1)}
    assert len(index.data["mains"]) == 20
    assert sum(len(index.data[k]) for k in ("pdfs", "docs", "sources")) == 1000
    stats["index_idle_ms"] = measure(index.update, rounds)

    def edit():
        revision = index.rev
        with (root / "0" / "notes.tex").open("a") as source:
            source.write("Update\n")
        index.update()
        assert index.rev > revision

    stats["index_edit_ms"] = measure(edit, rounds)
    library = tv.Library()
    for number in range(12):
        project = base / f"project-{number}"
        project.mkdir()
        for i in range(6):
            (project / f"{i}.pdf").write_bytes(pdf)
        for i in range(60):
            (project / f"{i}.csv").write_text("sample,result\n1,OK\n")
        library.register(tv.options(["add", str(project), "--project"]))
    app = tv.App(tv.options(["library", "--token", "benchmark"]))
    try:
        app.scan()
        assert len(app.library_view()["projects"]) == 12
        assert len(app.snapshot()) == 72
        stats["library_idle_ms"] = measure(app.scan, rounds)
        stats["library_view_ms"] = measure(app.library_view, rounds)
        browser = Browser(app)
        browser.login("benchmark")
        for label, url in (("full", "/api/state"), ("summary", "/api/state?summary=1")):
            code, _, payload = browser.request(url)
            assert code == 200 and json.loads(payload)["h"] == app.state_hash()
            stats[f"poll_{label}_bytes"] = len(payload)
    finally:
        app.close()
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rounds", default=11, type=int, help="median of N samples after first scan"
    )
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    with tempfile.TemporaryDirectory(prefix="texview-benchmark-") as tmp:
        result = benchmark(Path(tmp).resolve(), args.rounds)
    print(json.dumps({"version": tv.VERSION, "rounds": args.rounds, **result}, indent=2))


if __name__ == "__main__":
    main()
