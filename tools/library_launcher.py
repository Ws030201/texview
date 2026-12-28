#!/usr/bin/env python3
"""Build a self-contained Windows double-click launcher with no saved credentials."""
import argparse
from pathlib import Path
import re

TARGET=r"(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}@)?[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,199}"
ROOT=Path(__file__).resolve().parents[1]
HEADER=r"""@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
title texview - OpenSSH
set "TEXVIEW_WINDOWS_LAUNCHER=%~f0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -Command "$src=[IO.File]::ReadAllText($env:TEXVIEW_WINDOWS_LAUNCHER); $at=$src.IndexOf(('# TEXVIEW '+'SCRIPT START'),[StringComparison]::Ordinal); if ($at -lt 0) { exit 1 }; & ([ScriptBlock]::Create($src.Substring($at)))"
if errorlevel 1 pause
endlocal
exit /b
# TEXVIEW SCRIPT START
"""


def connection_page():
    shell=(ROOT/"scripts/static/login.html").read_text()
    head,start,tail=shell.partition("    <!-- login form -->")
    _,end,foot=tail.partition("    <!-- end login form -->")
    form=(ROOT/"tools/connect.html").read_text()
    if not start or not end or "\n'@" in form:
        raise ValueError("Login template markers not found")
    html=head.replace("登录 · texview","连接项目库 · texview",1)+form+foot
    if 'type="password"' in html or "/api/login" in html or "\n'@" in html or "{{issue}}" in html:
        raise ValueError("A local SSH prompt must never request a password")
    return html.rstrip()


def render(target=""):
    if target and not re.fullmatch(TARGET,target):
        raise ValueError("Invalid SSH destination")
    code=(ROOT/"tools/library_windows.ps1").read_text(encoding="utf-8-sig")
    if code.count("@@HTML@@")!=1 or code.count("@@TARGET@@")!=1:
        raise ValueError("Missing launcher markers")
    body=code.replace("@@TARGET@@",target).replace("@@HTML@@",connection_page())
    return (HEADER+body).replace("\n","\r\n").encode("utf-8")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target",default="",help="SSH user@host or alias, no credentials")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    if args.target and not args.output:
        parser.error("Use --output outside the distribution for a personal launcher")
    path=args.output or ROOT/"client/texview-library.cmd"
    if path.is_symlink() or args.target and path.resolve().is_relative_to(ROOT):
        parser.error("Choose a regular file outside the distribution")
    data=render(args.target)
    path.write_bytes(data)
    if args.target:
        path.chmod(0o600)
    print(path,len(data),"bytes")


if __name__=="__main__":
    main()
