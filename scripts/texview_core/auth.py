"""Session, capability and one-time ticket checks."""

from __future__ import annotations

import contextlib
import dataclasses
import hmac
import secrets
import threading
import time
from http.cookies import CookieError, SimpleCookie

from .files import Problem


@dataclasses.dataclass
class Session:
    role: str
    csrf: str = dataclasses.field(default_factory=lambda: secrets.token_urlsafe(24))
    access: float = dataclasses.field(default_factory=time.monotonic)


class Auth:
    def __init__(self, token, admin, port, organizer=None):
        self.token, self.admin, self.organizer = token, admin, organizer
        self.cookie = f"texview_{port}_{secrets.token_hex(4)}"
        self.sessions, self.tickets = {}, {}
        self.lock = threading.Lock()

    @staticmethod
    def equal(value, expected):
        return bool(
            expected and value and hmac.compare_digest(str(value).encode(), str(expected).encode())
        )

    def ticket(self):
        with self.lock:
            self.tickets = {k: v for k, v in self.tickets.items() if v > time.monotonic()}
            if len(self.tickets) >= 256:
                del self.tickets[next(iter(self.tickets))]
            key = secrets.token_urlsafe(24)
            self.tickets[key] = time.monotonic() + 60
            return key

    def authenticate(self, headers, qs, password=None):
        """Return (session, new cookie). Never promote a URL credential to admin."""
        role = None
        with self.lock:
            now = time.monotonic()
            if password is not None:
                if self.equal(password, self.admin):
                    role = "admin"
                elif self.equal(password, self.organizer):
                    role = "organizer"
                elif self.equal(password, self.token):
                    role = "read"
                else:
                    return None, None
            elif "ticket" in qs:
                if self.tickets.pop(qs["ticket"][0], 0) <= now:
                    return None, None
                role = "read"
            elif "token" in qs:
                if not self.equal(qs["token"][0], self.token):
                    return None, None
                role = "read"
            else:
                auth = headers.get("Authorization", "")
                if auth.startswith("Bearer "):
                    if self.equal(auth[7:], self.admin):
                        return Session("admin"), None
                    if self.equal(auth[7:], self.token):
                        return Session("read"), None
                    return None, None
                jar = SimpleCookie()
                with contextlib.suppress(CookieError):
                    jar.load(headers.get("Cookie", ""))
                sid = jar[self.cookie].value if self.cookie in jar else ""
                existing = self.sessions.get(sid)
                if existing and now - existing.access < 86400:
                    existing.access = now
                    return existing, None
                if self.token:
                    return None, None
                role = "read"
            return self._issue_locked(role)

    def _issue_locked(self, role):
        if len(self.sessions) >= 512:
            del self.sessions[min(self.sessions, key=lambda k: self.sessions[k].access)]
        sid = secrets.token_urlsafe(32)
        self.sessions[sid] = Session(role)
        return self.sessions[sid], f"{self.cookie}={sid}; Path=/; HttpOnly; SameSite=Strict"

    def logout(self, current):
        with self.lock:
            sid = next((k for k, s in self.sessions.items() if s is current), None)
            if sid is not None:
                del self.sessions[sid]
        return f"{self.cookie}=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict"

    def switch_library_access(self, current, body):
        """Rotate both the HttpOnly cookie and CSRF token on every role change."""
        role = body.get("role")
        if not self.organizer or role not in ("read", "organizer"):
            raise Problem(403, "此网站不允许切换整理权限")
        if role == "organizer" and not self.equal(body.get("token"), self.organizer):
            raise Problem(403, "整理口令不正确，请重试")
        with self.lock:
            key = next((k for k, session in self.sessions.items() if session is current), None)
            if key is None:
                raise Problem(403, "请在项目库中重新登录")
            del self.sessions[key]
            return self._issue_locked(role)
