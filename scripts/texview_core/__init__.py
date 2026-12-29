"""Read-only by default LaTeX viewer. The command-line entry lives in scripts/texview.py."""

from __future__ import annotations

from pathlib import Path

VERSION = "1.1.1"
HERE = Path(__file__).resolve().parent.parent
STATIC = HERE / "static"
DEFAULT_PORT = 8766
ENTRY = HERE / "texview.py"
CLI_HELP = """texview — a read-only by default LAN viewer for LaTeX projects (Python 3.11+).

Use 'add DIR' to register a paper, 'library' for the project shelf and 'projects'
to inspect the catalog. 'preview' and 'serve' keep their own permission scopes.
All browser resources are siblings in static/.
"""
