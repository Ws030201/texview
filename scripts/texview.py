#!/usr/bin/env python3
"""Stable entry point for texview commands, installed skills and Python integrations."""

# This module intentionally re-exports the original Python API.
# ruff: noqa: F401
from __future__ import annotations

import sys
from pathlib import Path


def main(argv=None):
    """Keep offline commands independent of the server, including during repair."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--version"]:
        from texview_core import VERSION

        print("texview", VERSION)
        return 0
    if argv[:1] == ["doctor"]:
        from texview_core.installation import doctor

        return doctor(argv[1:])
    if argv[:1] == ["check"]:
        import runpy

        from texview_core.installation import checker_path

        try:
            return runpy.run_path(str(checker_path()))["main"](argv[1:])
        except (OSError, ValueError) as error:
            print("texview · " + str(error), file=sys.stderr)
            return 1
    from texview_core.cli import run

    return run(argv)


# Python -I excludes the script directory. Use only the trusted installation and
# leave neither a search path nor a bytecode cache behind when embedded.
_saved_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    if __name__ == "__main__":
        if sys.argv[1:2] == ["_isolated"]:
            from texview_core.process import isolated_child

            sys.exit(isolated_child())
        sys.exit(main())
    else:
        import os
        import secrets
        import shutil
        import signal
        import socket
        import subprocess
        import time

        from texview_core import DEFAULT_PORT, HERE, STATIC, VERSION
        from texview_core.application import App
        from texview_core.arguments import options
        from texview_core.assets import (
            PROJECT_FILE_LIMIT,
            PROJECT_TEXT_BYTES,
            DirectoryIndex,
            open_figure,
        )
        from texview_core.auth import Auth, Session
        from texview_core.catalog import LIBRARY_COMMANDS, Library, library_command
        from texview_core.cli import (
            Server,
            demo,
            detached,
            keep_ssh,
            manage_instance,
            managed_session,
            pid_record,
            preview_session,
            serve,
            show_info,
            show_preview,
            startup_error,
        )
        from texview_core.compiler import build, copy_inputs, prepare_revision
        from texview_core.control import Control, NoInstance, WrongInstance, peer, query_instance
        from texview_core.downloads import ZIP_LIMIT
        from texview_core.files import (
            MAX_TEXT,
            SCAN_LIMIT,
            Problem,
            directory_fd,
            file_info,
            open_local,
            read_text,
            relative_parts,
            safe,
            valid_external_pdf,
            version,
            walk,
        )
        from texview_core.history import HISTORY, capture_pdf, list_history, publish
        from texview_core.http import H, byte_range, clean_query
        from texview_core.installation import checker_path, doctor
        from texview_core.latex import MAX_LOG, BuildConfig, BuildLog, parse_log, pick_engine
        from texview_core.manuscripts import Index, Paper, discover
        from texview_core.process import isolated_child, run_tool
        from texview_core.project import Project, preview_status
        from texview_core.qr import qr_matrix, qr_text
        from texview_core.scheduler import BuildScheduler
        from texview_core.settings import (
            SITE_FILE,
            lan_ip,
            lan_preview_ip,
            managed_key,
            management_home,
            read_site,
            ssh_project,
            validate_site,
        )
        from texview_core.tex import is_main_tex
        from texview_core.versions import recent_commits, source_diff, source_text
        from texview_core.word import word_picture
except ModuleNotFoundError as error:
    if __name__ != "__main__" or not (error.name or "").startswith("texview_core"):
        raise
    sys.exit(
        f"texview · Missing {error.name}. Restore the complete scripts directory and run doctor."
    )
finally:
    sys.path.pop(0)
    sys.dont_write_bytecode = _saved_bytecode
