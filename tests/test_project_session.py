"""Windows launcher handshake and local instance identity checks."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock

import texview as tv
from support import manuscript


class Launcher(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"论文 项目 \" ' & spaces"
        manuscript(self.root)
        env=mock.patch.dict(os.environ,{"TEXVIEW_HOME":tmp.name+"/isolated"})
        env.start()
        self.addCleanup(env.stop)

    def prepare(self,*options,path=None,profile="a"*32,instance=""):
        packet=json.dumps({"path":str(path or self.root),"profile":profile,"instance":instance},
                          ensure_ascii=False).encode()+b"\r\n"
        fake=types.SimpleNamespace(buffer=io.BytesIO(packet))
        with mock.patch.object(tv.sys,"stdin",fake):
            return tv.options(["serve","--ssh-session","--project-stdin","--port","59008",*options])

    def test_default_read_only_and_no_implicit_projects(self):
        settings=tv.management_home()
        settings.mkdir()
        (settings/"config.toml").write_text('projects=["unused"]\nbind="0.0.0.0"\n')
        args=self.prepare()
        self.assertEqual(args.dirs,[str(self.root)])
        self.assertEqual(args.bind,"127.0.0.1")
        self.assertTrue(args.token)
        self.assertFalse(args.detach or args.track_pdf or args.build or args.keep_running)
        self.assertEqual(tv.managed_key(tv.App(args)),"")

    def test_project_packet_and_flag_validation(self):
        for raw in (b"[]\n",b"{}\n",b"\xff\n",b" "*16384+b"\n",b'{"path":"relative"}\n',
                    b'{"path":"/"}\n',b'{"path":"/tmp","override":true}\n',b'{"path":"/tmp"}'):
            with self.subTest(raw=raw[:30]),self.assertRaises(ValueError):
                tv.ssh_project(io.BytesIO(raw))
        with self.assertRaises(ValueError):
            self.prepare("--keep-running",profile="")
        with self.assertRaises(ValueError):
            self.prepare(instance="a"*32)
        with self.assertRaises(ValueError):
            self.prepare("--keep-running",instance="123")
        for extra in (["--bind","0.0.0.0"],["--no-token"],["--detach"],["--allow-projects-under",str(self.root)],
                      ["--example","minimal"],["--build","--track-pdf"],["--port","0"]):
            with self.subTest(extra=extra),self.assertRaises(SystemExit),contextlib.redirect_stderr(io.StringIO()):
                self.prepare(*extra)
        for cmd in (["stop","--if-id","wrong"],["open","--if-id","a"*32],["serve","--keep-running"]):
            with self.assertRaises(SystemExit),contextlib.redirect_stderr(io.StringIO()):
                tv.options(cmd)

    def test_persistent_key_includes_root_profile_and_mode(self):
        other=self.root.parent/"another"
        manuscript(other)
        def fingerprint(*options,**values):
            return tv.managed_key(tv.App(self.prepare("--keep-running",*options,**values)))
        expected=fingerprint()
        self.assertEqual(expected,fingerprint(instance="f"*32))
        self.assertEqual(len({expected,fingerprint("--pdf-only"),fingerprint("--build"),
                              fingerprint("--track-pdf"),fingerprint(profile="b"*32),fingerprint(path=other)}),6)

    def test_validation_precedes_ticket_or_stop(self):
        app=tv.App(self.prepare("--keep-running"))
        info=tv.Control(app,59008).info()
        self.assertNotIn(str(self.root),json.dumps(info))
        for cmd,kwargs in (("stop",dict(expected="f"*32)),("ticket",dict(managed="bad"))):
            with self.subTest(cmd=cmd),mock.patch.object(tv.socket,"socket"),\
                    mock.patch("texview_core.control.receive",return_value=info),\
                    mock.patch("texview_core.control.peer",return_value=info["pid"]),\
                    mock.patch("texview_core.control.send_control") as send,self.assertRaises(tv.WrongInstance):
                try:
                    tv.query_instance(59008,cmd,**kwargs)
                finally:
                    send.assert_not_called()

    def test_keep_running_reattaches_only_via_private_control_socket(self):
        app=tv.App(self.prepare("--keep-running",instance="b"*32))
        with mock.patch("texview_core.cli.query_instance",return_value={"id":"b"*32}) as query,\
                mock.patch("texview_core.cli.keep_ssh",return_value=0),mock.patch("texview_core.cli.detached") as fork:
            tv.managed_session(app.args,app)
            query.assert_called_once_with(59008,"ticket",expected="b"*32,managed=tv.managed_key(app))
            fork.assert_not_called()
        with mock.patch("texview_core.cli.query_instance",side_effect=tv.WrongInstance()),\
                mock.patch("texview_core.cli.detached") as fork,self.assertRaises(OSError):
            try:
                tv.managed_session(app.args,app)
            finally:
                fork.assert_not_called()

    def test_windows_package_entries_and_encoding(self):
        client=tv.HERE.parent/"client"
        self.assertIn("texview-papers.ps1",(client/"texview-papers.cmd").read_text("ascii"))
        self.assertIn("-STA",(client/"texview-papers.cmd").read_text("ascii"))
        for p in client.glob("*.ps1"):
            raw=p.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"),p.name)
            self.assertNotIn(b"\n",raw.replace(b"\r\n",b""))
            self.assertNotIn("StrictHostKeyChecking=no",raw.decode("utf-8"))
        engine=(client/"texview.ps1").read_text("utf-8-sig")
        self.assertIn("Write-TexviewPaperPacket $tunnel.StandardInput.BaseStream",engine)
        self.assertIn("--if-id",engine)
        self.assertNotIn("Stop-Process",engine)
        self.assertLess(engine.index("Test-TexviewInstance ([int]$localPort)"),engine.index("Start-Process -FilePath"))
