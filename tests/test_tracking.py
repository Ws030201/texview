import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

import texview as tv
from support import application, Browser, manuscript
from test_build import until


def pdf(body):
    data=b"%PDF-1.4\n"+body+b"\n"
    return data+b"xref\n0 1\n0000000000 65535 f \ntrailer\n<< /Size 1 >>\nstartxref\n"+str(len(data)).encode()+b"\n%%EOF\n"


class Tracking(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()/"paper"
        self.tex=manuscript(self.root)
        self.output=self.root/"main.pdf"
        self.output.write_bytes(pdf(b"first"))
        env=mock.patch.dict(os.environ,{"TEXVIEW_HOME":tmp.name+"/home"})
        env.start()
        self.addCleanup(env.stop)

    def setup_app(self,*args):
        app=application(self.root,extra=args)
        self.addCleanup(app.close)
        return app,app.snapshot()[0]

    def test_only_enabled_tracker_writes_after_two_observations(self):
        app,p=self.setup_app()
        p.observe_pdfs(app.captures)
        p.observe_pdfs(app.captures)
        self.assertTrue(app.captures.empty())
        self.assertFalse((self.root/".texview").exists())
        app,p=self.setup_app("--track-pdf")
        p.observe_pdfs(app.captures)
        self.assertTrue(app.captures.empty())
        self.output.write_bytes(pdf(b"replacement"))
        app.scan()
        p.observe_pdfs(app.captures)
        self.assertTrue(app.captures.empty())
        p.observe_pdfs(app.captures)
        args=app.captures.get_nowait()
        self.output.write_bytes(pdf(b"renamed"))
        with self.assertRaises(tv.Problem):
            tv.capture_pdf(*args,app.stop_event)
        self.assertFalse(tv.list_history(p,"main.tex"))

    def test_incomplete_and_identical_replacements(self):
        a,p=self.setup_app("--track-pdf")
        def archive(body):
            self.output.write_bytes(body)
            v=tv.file_info(self.root,"main.pdf")["v"]
            return tv.capture_pdf(p,"main.tex","main.pdf",v,a.stop_event)
        key=archive(pdf(b"first"))
        for body in (b"%PDF", pdf(b"xx")[:-9], b"%PDF\n"+b"x"*50+b"startxref\n10\n%%EOF"):
            with self.assertRaises(tv.Problem):
                archive(body)
        self.assertEqual(key,archive(pdf(b"first")))
        self.assertNotEqual(key,archive(pdf(b"second")))
        self.assertEqual([e["kind"] for e in tv.list_history(p,"main.tex")],["external"]*2)
        self.assertFalse(list((self.root/".texview").rglob("*.tex")))

    def test_tracker_and_readonly_restart(self):
        a,p=self.setup_app("--track-pdf")
        with mock.patch.object(tv.subprocess,"Popen",side_effect=AssertionError("no compilers")):
            a.start()
            until(lambda:bool(p.archives))
            row=a.files(p,True)["mains"][0]
            self.assertIn("archive",row)
            a.close()
        a,p=self.setup_app()
        self.assertEqual(a.files(p,True)["mains"][0],{k:v for k,v in row.items() if k!="tracking"})
        self.output.write_bytes(pdf(b"newer"))
        a.scan()
        self.assertNotIn("archive",a.files(p,True)["mains"][0])

    def test_standalone_pdf_history_restricted_and_safe(self):
        self.tex.unlink()
        a,p=self.setup_app("--track-pdf","--pdf-only")
        a.start()
        until(lambda:bool(p.archives))
        b=Browser(a);b.login("read")
        row=b.get("/api/files?p=paper")["pdfs"][0]
        history=b.get("/api/history?p=paper&m=main.pdf")
        self.assertEqual(row["archive"],history[0]["id"])
        route="/api/version?p=paper&id="+row["archive"]+"&m="
        self.assertEqual(b.request(route+"main.pdf")[2],self.output.read_bytes())
        self.assertEqual(b.request(route+"other.pdf")[0],404)
        self.assertEqual(b.request(route+"../main.pdf")[0],404)
        self.assertEqual(b.request("/api/log?p=paper&m=main.tex")[0],403)
    def test_catalog_reuses_metadata_and_keeps_file_checks(self):
        a,p=self.setup_app("--track-pdf")
        def publish(body):
            self.output.write_bytes(pdf(body))
            v=tv.file_info(self.root,"main.pdf")["v"]
            return tv.capture_pdf(p,"main.tex","main.pdf",v,a.stop_event)
        first=publish(b"one")
        tv.list_history(p,"main.tex")
        original=tv.open_local
        calls=[]
        def observe(root,rel,**kwargs):
            if rel.endswith(".json"):
                calls.append(rel)
            return original(root,rel,**kwargs)
        with mock.patch.object(tv,"open_local",side_effect=observe):
            self.assertEqual(tv.list_history(p,"main.tex")[0]["id"],first)
            self.assertEqual(calls,[])
            second=publish(b"two")
            self.assertEqual(len(tv.list_history(p,"main.tex")),2)
            self.assertEqual(calls,[tv.HISTORY+"/"+second+".json"])
        meta=self.root/tv.HISTORY/(second+".json")
        external=self.root.parent/"outside.json"
        meta.rename(external)
        meta.symlink_to(external)
        self.assertEqual([x["id"] for x in tv.list_history(p,"main.tex")],[first])
        b=Browser(a);b.login("read")
        self.assertEqual(b.request("/api/version?p=paper&m=main.tex&id="+second)[0],404)

    def test_unrelated_figures_not_archived_when_main_exists(self):
        (self.root/"fig.pdf").write_bytes(pdf(b"figure"))
        a,p=self.setup_app("--track-pdf")
        for _ in range(2):
            p.observe_pdfs(a.captures)
        self.assertEqual(a.captures.qsize(),1)
        self.assertEqual(a.captures.get_nowait()[1:3],("main.tex","main.pdf"))
