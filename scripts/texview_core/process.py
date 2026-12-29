"""Bounded and supervised execution of explicitly permitted tools."""

from __future__ import annotations

import codecs
import contextlib
import ctypes
import json
import os
import platform
import resource
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

from . import ENTRY
from .files import MAX_TEXT, Problem


def restrict_filesystem(read, write, executables):
    """Landlock is applied in a separate, single-threaded child, never the HTTP process.

    ABI 3 covers truncation as well as file creation. The calling environment
    supplies only copied project inputs, scratch space and trusted runtime files.
    """
    if sys.platform != "linux" or platform.machine() not in {"x86_64", "aarch64", "riscv64"}:
        raise RuntimeError("编译隔离需要支持 Landlock 的 Linux 环境")
    libc = ctypes.CDLL(None, use_errno=True)

    def call(n, *args):
        code = libc.syscall(n, *args)
        if code < 0:
            raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
        return code

    class Rules(ctypes.Structure):
        _fields_ = [("fs", ctypes.c_uint64), ("network", ctypes.c_uint64)]

    class Beneath(ctypes.Structure):
        _layout_ = "ms"
        _pack_ = 1
        _fields_ = [("access", ctypes.c_uint64), ("parent", ctypes.c_int32)]

    create, add, enforce = 444, 445, 446
    abi = call(create, 0, 0, 1)
    if abi < 3:
        raise RuntimeError("Landlock ABI 需要 3 或更新版本")
    rules = Rules((1 << 15) - 1, 3 if abi >= 4 else 0)
    ruleset = call(create, ctypes.byref(rules), 16 if abi >= 4 else 8, 0)
    execute, read_file, read_dir = 1, 4, 8
    # Scratch files may be renamed and removed; links, devices and sockets are denied.
    rw = read_file | read_dir | 2 | 16 | 32 | 128 | 256 | 8192 | 16384

    def grant(path, access):
        try:
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        except FileNotFoundError:
            return
        try:
            if not stat.S_ISDIR(os.fstat(fd).st_mode):
                access &= execute | 2 | read_file | 16384
            entry = Beneath(access, fd)
            call(add, ruleset, 1, ctypes.byref(entry), 0)
        finally:
            os.close(fd)

    try:
        for path in read:
            grant(path, read_file | read_dir)
        for path in write:
            grant(path, rw)
        for path in executables:
            grant(path, execute | read_file)
        grant("/dev/null", 2 | read_file | 16384)
        if libc.prctl(38, 1, 0, 0, 0):  # PR_SET_NO_NEW_PRIVS
            raise OSError(ctypes.get_errno(), "no_new_privs")
        call(enforce, ruleset, 0)
    finally:
        os.close(ruleset)


def isolated_child():
    try:
        spec = json.loads(sys.argv[2])
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (512 << 20, 512 << 20))
        restrict_filesystem(spec["read"], spec["write"], spec["exec"])
        os.execv(spec["command"][0], spec["command"])
    except (RuntimeError, ValueError, OSError) as e:
        print(f"texview: 无法在隔离环境中执行命令 · {e}", file=sys.stderr)
        return 126


def runtime_paths(command, source, output=None):
    """No home directory, shell startup files or project-specific executable paths."""
    binary = shutil.which(command[0])
    if not binary:
        raise Problem(409, f"未安装 {command[0]}，请检查 PATH")
    binary = Path(binary).absolute()
    read = [
        str(source),
        "/usr/lib",
        "/usr/lib64",
        "/lib",
        "/lib64",
        "/usr/share/locale",
        "/etc/ld.so.cache",
        "/etc/localtime",
        "/usr/share/zoneinfo",
        "/dev/urandom",
    ]
    executables = [str(binary)]
    # The ELF interpreter must be executable. The libraries themselves only need read access.
    for root in ("/lib", "/lib64", "/usr/lib", "/usr/lib64"):
        for pattern in ("ld-linux*.so.*", "*-linux-gnu/ld-linux*.so.*"):
            executables.extend(str(p) for p in Path(root).glob(pattern))
    env = {
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "HOME": str(output or "/nonexistent"),
        "PATH": os.pathsep.join(
            dict.fromkeys([str(binary.parent), "/usr/local/bin", "/usr/bin", "/bin"])
        ),
    }
    if command[0] == "git":
        env.update(
            GIT_OPTIONAL_LOCKS="0",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL="/dev/null",
            GIT_NO_REPLACE_OBJECTS="1",
            GIT_TERMINAL_PROMPT="0",
            GIT_NO_LAZY_FETCH="1",
            GIT_LITERAL_PATHSPECS="1",
            GIT_PAGER="cat",
        )
    else:
        read += [
            "/etc/texmf",
            "/var/lib/texmf",
            "/usr/share/texmf",
            "/usr/share/texlive",
            "/usr/local/share/texmf",
            "/etc/fonts",
            "/etc/papersize",
            "/usr/share/fontconfig",
            "/usr/share/fonts",
            "/usr/local/share/fonts",
            "/var/cache/fontconfig",
            "/etc/perl",
            "/usr/share/perl",
            "/usr/share/perl5",
            "/usr/share/libpaper",
        ]
        allowed = (
            "latexmk",
            "pdflatex",
            "xelatex",
            "bibtex",
            "bibtex8",
            "biber",
            "dvipdfmx",
            "xdvipdfmx",
            "kpsewhich",
            "makeindex",
            "sh",
            "perl",
            "env",
            "texlua",
        )
        # Respect discovery order even when latexmk, Perl and TeX come from separate installations.
        bin_dirs = {str(binary.parent), "/usr/bin", "/bin"}
        for tool in allowed:
            found = shutil.which(tool)
            if not found:
                continue
            p = Path(found).absolute()
            executables.append(str(p))
            bin_dirs.add(str(p.parent))
            # TeX Live standalone installations have bin/<arch>/ and sibling texmf trees.
            if p.parent.parent.name == "bin":
                tl = p.parent.parent.parent
                if (tl / "texmf-dist").is_dir():
                    read.extend(
                        str(tl / n)
                        for n in (
                            "texmf-dist",
                            "texmf-var",
                            "texmf-config",
                            "texmf-local",
                            "texmf.cnf",
                            "texmfcnf.lua",
                        )
                    )
                    read.append(str(p.parent))
        original = os.environ.get("PATH", os.defpath).split(os.pathsep)
        env["PATH"] = os.pathsep.join(
            dict.fromkeys(d for d in [*original, *sorted(bin_dirs)] if d in bin_dirs)
        )
        if output:
            env.update(
                TMPDIR=str(output),
                TEXMFVAR=str(output / "var"),
                TEXMFCONFIG=str(output / "config"),
                TEXMFHOME=str(output / "local"),
                XDG_CACHE_HOME=str(output / "cache"),
                TEXMFOUTPUT=str(output),
                openin_any="p",
                openout_any="p",
                shell_escape="f",
            )
    spec = {
        "command": [str(binary), *command[1:]],
        "read": sorted(set(read)),
        "exec": sorted(set(executables)),
        "write": [str(output)] if output else [],
    }
    return spec, env


def terminate_group(proc):
    """Operate only on the new session created by run_tool."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, signal.SIGTERM)
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=0.7)
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


def run_tool(
    command,
    *,
    cwd,
    source,
    output=None,
    timeout=20,
    stop=None,
    emit=None,
    separate=False,
    limit=MAX_TEXT,
):
    spec, env = runtime_paths(command, source, output)
    proc = subprocess.Popen(
        [sys.executable, "-I", "-B", "-S", str(ENTRY), "_isolated", json.dumps(spec)],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE if separate else subprocess.STDOUT,
        start_new_session=True,
        bufsize=0,
    )
    deadline = time.monotonic() + timeout
    stdout = bytearray()
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    try:
        with selectors.DefaultSelector() as poll:
            poll.register(proc.stdout, selectors.EVENT_READ)
            if separate:
                poll.register(proc.stderr, selectors.EVENT_READ)
            while poll.get_map() or proc.poll() is None:
                if stop and stop.is_set():
                    raise Problem(409, "任务已取消")
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(command, timeout)
                for event, _ in poll.select(0.1):
                    block = os.read(event.fd, 65536)
                    if not block:
                        poll.unregister(event.fileobj)
                        continue
                    if event.fileobj is proc.stdout and (separate or not emit):
                        if len(stdout) + len(block) > limit:
                            raise Problem(413, "命令输出超过上限")
                        stdout.extend(block)
                    elif emit:
                        emit(decoder.decode(block))
            code = proc.wait()
            if emit:
                emit(decoder.decode(b"", final=True))
            return code, bytes(stdout)
    except BaseException:
        terminate_group(proc)
        raise
    finally:
        proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()
