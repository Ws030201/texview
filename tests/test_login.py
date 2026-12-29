"""Keep credential boundaries, portable entry points and release hygiene explicit."""
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from support import Browser, application, manuscript
from tools import library_launcher, public_source


class Login(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        manuscript(self.project)
        self.app = application(self.project)
        self.addCleanup(self.app.close)
        self.browser = Browser(self.app)

    def test_credential_pages_use_distinct_fresh_nonces(self):
        nonces = set()
        for kind, expected in (("ticket", "票据已使用或已过期"), ("token", "访问口令无效")):
            status, headers, data = self.browser.request(f"/?p=demo&{kind}=sensitive-example%3Cscript%3E")
            self.assertEqual(status, 401)
            self.assertNotIn(b"sensitive-example", data)
            self.assertNotIn(b"{{", data)
            self.assertIn(expected, data.decode())
            self.assertNotIn("Set-Cookie", headers)
            self.assertEqual(headers["Cache-Control"], "no-store")
            csp = headers["Content-Security-Policy"]
            nonce = re.search(r"script-src 'nonce-([\w-]+)'", csp)[1]
            self.assertNotIn(nonce, nonces)
            nonces.add(nonce)
            self.assertNotIn("unsafe-inline", csp)
            self.assertIn("style-src 'nonce-" + nonce + "'", csp)
            for tag in re.findall(r"<(?:script|style)\b[^>]*>", data.decode()):
                self.assertIn('nonce="' + nonce + '"', tag)
            self.assertIn(b"/api/login", data)
            self.assertNotIn(b"/api/connect", data)
            self.assertNotIn(b'id="server"', data)

    def test_server_has_no_ssh_bridge(self):
        self.browser.login("admin")
        for path in ("info", "connect", "status", "cancel"):
            status, _, _ = self.browser.request("/api/" + path, "POST", {"server": "example.invalid"})
            self.assertNotEqual(status, 200, path)

    def test_local_ssh_form_only_accepts_connection_fields(self):
        html = library_launcher.connection_page()
        self.assertEqual(re.findall(r'<input id="([^"]+)"', html),
                         ["server", "loginName", "remember", "sshPort"])
        self.assertNotIn('type="password"', html)
        self.assertNotIn("/api/login", html)
        self.assertNotIn("{{issue}}", html)
        self.assertNotRegex(html, r'(?:href|src)="https?://')
        self.assertIn("X-Texview-Launch", html)
        self.assertIn("history.replaceState", html)
        self.assertIn("sessionStorage.removeItem", html)


class CleanArchive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)
        self.root = library_launcher.ROOT

    def test_only_explicit_inputs_and_regular_zip_entry(self):
        source = self.temp / "stage"
        public_source.stage(self.root, source)
        # Local additions, even under shipped directories, must stay local.
        for name in ("docs/private.png", "client/Open-personal.cmd", "examples/minimal/main.pdf",
                     "scripts/static/login-old.js", "scripts/texview_core/local.py",
                     "tools/secret.py", ".env", "library.json"):
            (source / name).write_bytes(b"should-never-be-included")
        archive = self.temp / "src.zip"
        public_source.write_zip(source, archive)
        with zipfile.ZipFile(archive) as z:
            expected = {"texview/" + p.as_posix() for p in public_source.names(source)}
            self.assertEqual(set(z.namelist()), expected | {"texview/texview.py"})
            self.assertIn("texview/.gitignore", expected)
            self.assertIn("texview/scripts/static/vendor/pdfjs/LICENSE", expected)
            self.assertEqual(z.read("texview/texview.py"), public_source.ENTRY)
            self.assertEqual(z.read("texview/client/texview-library.cmd"), library_launcher.render())
            self.assertFalse(any((i.external_attr >> 28) == 10 for i in z.infolist()))

    def test_reject_private_values_and_preconfigured_launcher(self):
        with self.assertRaises(ValueError):
            public_source.check_data(Path("client/texview-library.cmd"),
                                     library_launcher.render("account@host"), self.root)
        for value in (str(self.root / "private").encode(), b"-----BEGIN " + b"PRIVATE KEY-----",
                      b"/?ticket=" + b"a" * 32, b"ghp_" + b"a" * 38,
                      b'organizer_token = "' + b"a" * 24 + b'"'):
            with self.assertRaises(ValueError):
                public_source.check_data(Path("example"), value, self.root)

    def test_reject_symlink_including_linked_ancestor_and_modified_manifest(self):
        outside = self.temp / "other"
        outside.mkdir()
        (outside / "photo.png").write_bytes(b"private data")
        source = self.temp / "stage"
        source.mkdir()
        (source / "docs").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            public_source.ordinary(source, Path("docs/photo.png"))
        with patch.object(public_source.installation, "MANIFEST_SHA256", "0" * 64), self.assertRaises(ValueError):
            public_source.names(self.root)
