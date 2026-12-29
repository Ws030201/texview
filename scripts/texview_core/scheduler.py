"""Per-manuscript build queue, debouncing and cancellation."""

from __future__ import annotations

import dataclasses
import secrets
import subprocess
import threading
import time

from .compiler import build
from .files import Problem, safe
from .latex import BuildLog
from .project import Project


@dataclasses.dataclass
class Job:
    project: Project
    rel: str
    due: float
    revision: dict | None = None
    stop: threading.Event = dataclasses.field(default_factory=threading.Event)


class BuildScheduler:
    """One active process group and at most one follow-up per canonical main."""

    def __init__(self, app):
        self.app = app
        self.condition = threading.Condition()
        self.pending = {}
        self.running = {}
        self.stopping = False
        self.workers = [
            threading.Thread(target=self.worker, daemon=True, name=f"texview-build-{n}")
            for n in range(2)
        ]

    def start(self):
        for worker in self.workers:
            worker.start()

    def submit(self, p, rel, *, auto=False, revision=None):
        p.check_main(rel)
        key = safe(p.root, rel)
        if not key:
            raise Problem(404, "主稿不存在")
        with self.condition:
            if self.stopping or not p.active:
                raise Problem(409, "项目正在关闭")
            if revision and (key in self.pending or key in self.running):
                raise Problem(409, "主稿正在构建，请稍后生成修订稿")
            if not auto and key in self.running:
                return "running"
            if len(self.pending) >= 128 and key not in self.pending:
                raise Problem(429, "构建队列已满")
            due = time.monotonic() + (self.app.args.debounce if auto else 0)
            previous = self.pending.get(key)
            if not previous or not previous.revision:
                self.pending[key] = Job(p, rel, due, revision)
            if key not in self.running:
                p.set_build(rel, {"status": "queued", "t": time.time(), "warnings": 0}, BuildLog())
            self.condition.notify_all()
        return "queued"

    def take(self):
        with self.condition:
            while not self.stopping:
                ready = [(j.due, k) for k, j in self.pending.items() if k not in self.running]
                if ready:
                    due, key = min(ready)
                    delay = due - time.monotonic()
                    if delay <= 0:
                        job = self.running[key] = self.pending.pop(key)
                        return key, job
                    self.condition.wait(delay)
                else:
                    self.condition.wait()
        return None

    def worker(self):
        while pair := self.take():
            key, job = pair
            p, rel = job.project, job.rel
            started = time.monotonic()
            log = BuildLog()
            state = {
                "status": "running",
                "t": time.time(),
                "warnings": 0,
                "id": secrets.token_hex(6),
            }
            p.set_build(rel, state, log)
            try:
                p.check_main(rel)
                result = build(p, rel, log, job.stop, job.revision)
            except subprocess.TimeoutExpired:
                result = {"status": "timeout", "error": "构建已超时"}
            except Exception as e:
                result = {"status": "cancelled" if job.stop.is_set() else "failed", "error": str(e)}
            if "error" in result:
                log.append("\ntexview · " + result["error"] + "\n")
            result.update(id=state["id"], duration=round(time.monotonic() - started, 3))
            p.set_build(rel, {**state, **result})
            p.index.dirty.set()
            with self.condition:
                del self.running[key]
                self.condition.notify_all()

    def release(self, p):
        with self.condition:
            p.active = False
            self.pending = {k: j for k, j in self.pending.items() if j.project is not p}
            for j in self.running.values():
                if j.project is p:
                    j.stop.set()
            self.condition.notify_all()

    def close(self):
        with self.condition:
            self.stopping = True
            self.pending.clear()
            for j in self.running.values():
                j.stop.set()
            self.condition.notify_all()
        for worker in self.workers:
            if worker.is_alive():
                worker.join(timeout=5)
