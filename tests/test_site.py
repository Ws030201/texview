"""The persistent site has its own restricted credentials and never enables builds."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock
from urllib.parse import urlencode

import texview as tv
from support import Browser, manuscript
from test_tracking import pdf
from tools import configure_site


class SiteBrowser(Browser):
    def request(self, path, *args, headers=None, **kwargs):
        h = {"Host": f"{self.app.args.bind}:{self.app.args.port}", **(headers or {})}
        return super().request(path, *args, headers=h, **kwargs)


class PrivateSite(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.home = self.work / "settings"
        self.config = self.home / tv.SITE_FILE
        patch = mock.patch.dict(os.environ, {"TEXVIEW_HOME": str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)
        self.site = dict(bind="192.168.30.12", network="192.168.30.0/24", port=8912)

    def create(self, organizer=True):
        configure_site.configure(**self.site, allow_organize=organizer, apply=True)
        args = tv.options(["library", "--site"])
        app = tv.App(args)
        self.addCleanup(app.close)
        app.scan()
        return app, SiteBrowser(app)

    def test_setup_preview_exclusive_secret_and_restarts(self):
        self.assertEqual(configure_site.configure(**self.site), self.config)
        self.assertFalse(self.home.exists())
        app, client = self.create()
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        old = self.config.read_bytes()
        with self.assertRaises(FileExistsError):
            configure_site.configure(**self.site, apply=True)
        self.assertEqual(old, self.config.read_bytes())
        self.assertNotEqual(app.auth.organizer, app.auth.token)
        self.assertTrue(app.args.quiet_start)
        self.assertIsNone(app.auth.admin)
        self.assertFalse(app.args.build)
        client.login(app.auth.token)
        (self.home / "config.toml").write_text('admin_token="ignore"\nprojects=["/unused"]')
        again = tv.App(tv.options(["library", "--site"]))
        self.addCleanup(again.close)
        self.assertFalse(again.auth.admin)
        self.assertEqual(app.auth.organizer, again.auth.organizer)
        self.assertEqual(app.auth.token, again.auth.token)
        self.assertNotEqual(app.auth.cookie, again.auth.cookie)
        self.assertEqual(SiteBrowser(again).request("/api/state", headers={"Cookie":client.cookie})[0], 401)
        SiteBrowser(again).login(app.auth.token)
        info = tv.Control(app, app.args.port).info()
        self.assertTrue(info["site"])
        self.assertNotIn(app.auth.token, json.dumps(info))
        self.assertNotIn(app.auth.organizer, json.dumps(info))

    def test_adoption_requires_same_instance_and_read_only_mode(self):
        adr = self.site["bind"]
        old = tv.secrets.token_urlsafe(20)
        record = dict(library=True, pdf_only=True, token=True, bind=adr,
                      url=f"http://{adr}:8912/?" + urlencode({"token":old}))
        expected = "5"*32
        with mock.patch.object(tv, "query_instance", return_value=record) as get:
            self.assertEqual(configure_site.current_reader(adr, 8912, expected), old)
            get.assert_called_once_with(8912, "open", expected=expected)
        for bad in ({"organize": True}, {"library":False}, {"bind":"127.0.0.1"}, {"site":True},
                    {"token":False}, {"build":True}, {"url":"http://other.test/"}):
            with mock.patch.object(tv, "query_instance", return_value={**record, **bad}):
                with self.assertRaises(ValueError):
                    configure_site.configure(**self.site, adopt_id=expected, apply=True)
        self.assertFalse(self.config.exists())

    def test_reject_permissive_malformed_linked_and_unbounded_config(self):
        with self.assertRaises(ValueError):
            tv.read_site()
        self.create()
        saved = self.config.read_bytes()
        self.config.chmod(0o644)
        with self.assertRaises(ValueError):
            tv.read_site()
        self.config.chmod(0o600)
        for raw in (b'token = "private-value', b"x"*4097, saved+b"other = true\n"):
            self.config.write_bytes(raw)
            with self.assertRaises(ValueError) as error:
                tv.read_site()
            self.assertNotIn("private-value", str(error.exception))
        other = self.work / "external"
        self.config.rename(other)
        self.config.symlink_to(other)
        with self.assertRaises(ValueError):
            tv.read_site()
        self.config.unlink()
        os.link(other,self.config)
        with self.assertRaises(ValueError):
            tv.read_site()

    def test_reject_public_or_mismatched_settings_and_unsafe_combinations(self):
        self.create()
        settings, _ = tv.read_site()
        for bad in ({"token":"short"}, {"organizer_token":settings["token"]}, {"port":True},
                    {"bind":"0.0.0.0"}, {"port":0}, {"port":65536}, {"bind":"192.168.90.1"},
                    {"network":"0.0.0.0/0"}, {"network":"192.168.30.1/24"},
                    {"bind":"203.0.113.2", "network":"203.0.113.0/24"}):
            with self.subTest(fields=list(bad)), self.assertRaises(ValueError):
                tv.validate_site({**settings, **bad})
        for extra in (["--organize"], ["--no-token"], ["--token","x"], ["--admin-token","x"],
                      ["--port","8800"], ["--build"], ["--ssh-session"], ["--json"],
                      ["--allow-git"], ["--allow-build-button"], ["--bind","0.0.0.0"], ["--detach"]):
            with self.subTest(extra=extra), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                tv.options(["library", "--site", *extra])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            tv.options(["serve","--site"])

    def test_socket_filter_and_target_host(self):
        app, client = self.create()
        server = types.SimpleNamespace(app=app)
        self.assertTrue(tv.Server.verify_request(server, None, ("192.168.30.222", 1000)))
        for ip in ("192.168.31.2", "10.1.0.2", "127.0.0.1", "198.51.100.1"):
            self.assertFalse(tv.Server.verify_request(server, None, (ip, 1000)))
        self.assertEqual(client.request("/", headers={"Host":"other.test"})[0], 421)
        code, headers, html = client.request("/")
        self.assertEqual(code, 401)
        self.assertIn("登录私人论文库", html.decode())
        self.assertNotIn(b"{{",html)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn(app.auth.token.encode(), html)
        self.assertNotIn(app.auth.organizer.encode(), html)
        self.assertTrue(tv.Server.verify_request(types.SimpleNamespace(
            app=tv.App(tv.options(["library"]))), None, ("172.16.0.1",1000)))

    def test_browser_role_switch_revokes_old_session_and_protects_sources(self):
        project = self.work / "paper"
        source = manuscript(project)
        source.with_suffix(".pdf").write_bytes(pdf(b"Private paper"))
        item = tv.Library().register(tv.options(["add", str(project)]))
        app, client = self.create()
        client.login(app.auth.token)
        old_cookie, old_csrf = client.cookie, client.csrf
        access = "/api/library/access"
        action = {"action":"star","ids":[item["id"]]}
        self.assertFalse(client.get("/api/library")["organize"])
        self.assertEqual(client.request("/api/library", "POST", action)[0], 403)
        bad = {"role":"organizer","token":app.auth.token}
        self.assertEqual(client.request(access, "POST", bad)[0], 403)
        upgrade = {"role":"organizer","token":app.auth.organizer}
        for fields in ({"X-Texview-CSRF":"wrong"}, {"Origin":"http://other.test"}):
            self.assertEqual(client.request(access, "POST", upgrade, headers=fields)[0], 403)
        self.assertEqual(client.request(access, "POST", upgrade)[0], 200)
        self.assertNotEqual(client.cookie,old_cookie)
        other = SiteBrowser(app)
        other.cookie = old_cookie
        self.assertEqual(other.request("/api/state")[0], 401)
        self.assertEqual(client.request("/api/library", "POST", action)[0], 403)
        state = client.get("/api/state")
        client.csrf = state["csrf"]
        self.assertNotEqual(client.csrf,old_csrf)
        self.assertTrue(state["caps"]["organize"])
        self.assertFalse(any(state["caps"][k] for k in ("admin","source","manage","build","git","latexdiff")))
        self.assertEqual(client.request("/api/library", "POST", action)[0], 200)
        self.assertTrue(client.get("/api/library")["items"][0]["starred"])
        for url in ("/api/projects","/api/build","/api/pair","/api/latexdiff"):
            self.assertEqual(client.request(url,"POST",action)[0],403)
        self.assertEqual(client.request("/api/library","POST",{**action,"action":"remove"})[0],400)
        self.assertNotEqual(client.request(f"/src/{item['id']}/main.tex")[0],200)
        other.cookie = client.cookie
        self.assertEqual(client.request(access,"POST",{"role":"read"})[0],200)
        self.assertEqual(other.request("/api/library")[0], 401)
        self.assertFalse(client.get("/api/library")["organize"])
        client.csrf = client.get("/api/state")["csrf"]
        self.assertEqual(client.request("/api/library","POST",action)[0],403)

    def test_organizer_only_by_password_and_never_public_or_admin(self):
        app, client = self.create()
        self.assertEqual(client.request("/?token="+app.auth.organizer)[0],401)
        self.assertEqual(client.request("/api/state", headers={
            "Authorization":"Bearer "+app.auth.organizer})[0],401)
        client.login(app.auth.organizer)
        self.assertTrue(client.get("/api/library")["organize"])
        data=json.dumps(client.get("/api/state"))
        self.assertNotIn(app.auth.organizer,data)
        self.assertNotIn(app.auth.token,data)
        read=SiteBrowser(app)
        read.request("/?ticket="+app.auth.ticket())
        self.assertFalse(read.get("/api/library")["organize"])

    def test_agent_registration_returns_only_the_address(self):
        app, _ = self.create()
        paper = manuscript(self.work / "project")
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(tv.main(["add",str(paper),"--json"]), 0)
        item = json.loads(stdout.getvalue())
        self.assertEqual(item["site_url"], "http://192.168.30.12:8912/")
        self.assertEqual(item["page_url"], item["site_url"] + "?p=" + item["id"])
        self.assertNotIn(app.auth.token,stdout.getvalue())
        self.assertNotIn(app.auth.organizer,stdout.getvalue())
        self.assertNotIn("token=",item["page_url"])
        self.assertEqual(item["project_url"],item["site_url"]+"#project="+item["project_id"])
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(tv.main(["add",str(paper.parent),"--project","--main",paper.name,"--json"]),0)
        grant=json.loads(stdout.getvalue())
        self.assertEqual(grant["page_url"],item["project_url"])
        self.assertEqual(grant["paper_url"],item["page_url"])
        for secret in (app.auth.token,app.auth.organizer):
            self.assertNotIn(secret,stdout.getvalue())

    def test_without_organizer_stays_read_only(self):
        app, client = self.create(False)
        client.login(app.auth.token)
        self.assertFalse(client.get("/api/library")["canOrganize"])
        self.assertEqual(client.request("/api/library/access","POST",{"role":"organizer"})[0],403)
