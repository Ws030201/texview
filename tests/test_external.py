"""Read-only, opt-in source access to diagnostics produced by external tools."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from urllib.parse import urlencode

import texview as tv
from support import application, Browser, manuscript


class ExternalLog(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"article"
        env=mock.patch.dict(os.environ,{"TEXVIEW_HOME":tmp.name+"/config"})
        env.start()
        self.addCleanup(env.stop)
        self.tex=manuscript(self.root,"doc/draft.tex",r"\input{part}")
        self.tex.with_name("part.tex").write_text("alpha\nbeta\n")
        self.out=self.root/"out"
        self.out.mkdir()
        (self.out/"draft.pdf").write_bytes(b"%PDF")
        self.log=self.out/"draft.log"
        self.log.write_text("! Undefined control sequence.\nl.9 \\bad\n./part.tex:2: Undefined control sequence.\n"
                            "LaTeX Warning: Reference 'example' undefined on input line 1.\n")
        self.url="/api/log?p=article&m=doc/draft.tex"

    def start(self,*args,token="read"):
        app=application(self.root,extra=args)
        self.addCleanup(app.close)
        b=Browser(app)
        b.login(token)
        return b

    def test_external_mtime_source_and_cursor(self):
        os.utime(self.log, (100,100))
        b=self.start()
        meta=b.get("/api/files?p=article")["mains"][0]["externalLog"]
        self.assertTrue(meta["stale"])
        self.assertEqual(meta["path"],"out/draft.log")
        result=b.get(self.url)
        self.assertEqual(result["status"],"external")
        self.assertEqual(result["warnings"],1)
        self.assertEqual([i["file"] for i in result["diagnostics"][:2]],["doc/draft.tex","doc/part.tex"])
        url=self.url+"&"+urlencode({"id":result["id"],"offset":result["offset"]})
        self.assertEqual(b.get(url)["log"],"")
        self.log.write_text("! New error\n")
        b.app.scan()
        self.assertIn("New error",b.get(url)["log"])
        self.assertFalse((self.root/".texview").exists())

    def test_block_log_symlink_unknown_manuscripts_and_pdf_only(self):
        b=self.start("--pdf-only")
        self.assertEqual(b.request(self.url)[0],403)
        self.assertNotIn("externalLog",b.get("/api/files?p=article")["mains"][0])
        b=self.start()
        external=self.root.parent/"secret.log"
        external.write_text("private")
        self.log.unlink()
        self.log.symlink_to(external)
        self.assertEqual(b.request(self.url)[0],404)
        b.app.scan()
        self.assertEqual(b.get(self.url)["log"],"")
        self.assertEqual(b.get("/api/log?p=article&m=doc/part.tex")["log"],"")
        self.assertEqual(b.request("/api/log?p=article&m=out/draft.log")[0],404)

    def test_metadata_routes_reject_escape_before_any_cache_lookup(self):
        b=self.start()
        foreign=self.root.parent/"private.tex"
        foreign.write_text("outside")
        (self.root/"escaped.tex").symlink_to(foreign)
        for route in ("log","history","version"):
            for name in ("../private.tex","%2e%2e%2fprivate.tex","escaped.tex","/private.tex","doc/../private.tex"):
                path="/api/"+route+"?p=article&m="+name+"&id=v1-000000000000"
                with self.subTest(route=route,name=name):
                    status,_,data=b.request(path)
                    self.assertEqual(status,404)
                    self.assertNotIn(b"outside",data)

    def test_bound_read_select_newest_and_favor_live_output(self):
        second=self.tex.with_suffix(".log")
        os.utime(self.log, (100,100))
        second.write_text("old" + "a"*tv.MAX_LOG + "\n! A very recent failure.\nl.2 \\unknown\n")
        b=self.start()
        result=b.get(self.url)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["external"],"doc/draft.log")
        self.assertLessEqual(len(result["log"]),tv.MAX_LOG)
        self.assertEqual(result["diagnostics"][-1]["line"],2)
        current=tv.BuildLog()
        current.append("running")
        b.app.project("article").set_build("doc/draft.tex",{"status":"running","id":"live"},current)
        self.assertEqual(b.get(self.url)["log"],"running")
