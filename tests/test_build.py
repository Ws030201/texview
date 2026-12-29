import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlencode

import texview as tv
from support import application, Browser, manuscript


EXAMPLES = Path(__file__).resolve().parents[1]/"examples"


def until(check, timeout=8):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if check():
            return
        time.sleep(.03)
    raise AssertionError("condition did not occur")


class BuildTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()/"paper"
        self.tex=manuscript(self.root)

    def copy_minimal(self):
        # Do not import PDFs or prior build history after someone tried the demo.
        for filename in ("main.tex","observations.tex"):
            shutil.copyfile(EXAMPLES/"minimal"/filename,self.root/filename)

    def make(self,*flags):
        app=application(self.root,extra=flags)
        self.addCleanup(app.close)
        return app,app.project("paper")

    def test_logs(self):
        data=tv.parse_log(r"""
(./chapter.tex
! Undefined control sequence.
l.27 \missing
Overfull \hbox (6.0pt too wide) in paragraph at lines 10--11
Underfull \vbox (badness 10000) has occurred while \output is active
LaTeX Warning: Reference 'ref' on page 1 undefined on input line 9.
Package natbib Warning: Citation 'key' on page 1 undefined on input line 12.
! Package fontspec Error: The font "NoFoo" cannot be found.
./chapter.tex:42: LaTeX Error: Missing \begin{document}.
""")
        self.assertEqual([d["kind"] for d in data],
                         ["Error","Overfull","Underfull","undefined reference","missing citation",
                          "missing font","Error"])
        self.assertEqual((data[0]["file"],data[0]["line"]),("chapter.tex",27))
        self.assertEqual(data[1]["line"],10)
        self.assertEqual(data[-1]["line"],42)

    def test_wrapped_font_and_citation_messages(self):
        issues=tv.parse_log("""./chapter.tex:8: Package fontspec Error: The font
(fontspec) "NotInstalled" cannot be found.
Package natbib Warning: Citation 'unknown' on page 3
(natbib) undefined on input line 33.
LaTeX Font Warning: Font shape 'OT1/f/foo/b' undefined
(Font) using fallback on input line 51.
""")
        self.assertEqual([(x["line"],x["kind"]) for x in issues],
                         [(8,"missing font"),(33,"missing citation"),(51,"missing font")])

    def test_engine_selection(self):
        with mock.patch.object(tv.shutil,"which",return_value=None):
            self.assertEqual(tv.pick_engine(self.tex)[0],"pdflatex")
            self.tex.write_text(r"\documentclass{ctexart}")
            self.assertEqual(tv.pick_engine(self.tex)[0],"xelatex")
        with mock.patch.object(tv.shutil,"which",return_value="/bin/latexmk"):
            cmd=tv.pick_engine(self.tex)
            self.assertEqual(cmd[:3],["latexmk","-norc","-xelatex"])
            self.assertIn("-no-shell-escape",cmd)
            self.assertEqual(tv.pick_engine(self.tex,tv.BuildConfig(engine="pdflatex"))[0],"pdflatex")

    def test_configuration(self):
        conf=self.root/".texview.toml"
        conf.write_text('[build]\nengine="xelatex"\nmain="main.tex"\noutput_dir="out"\nextra_args=["-synctex=1"]')
        manuscript(self.root,"another.tex")
        a,p=self.make("--engine","pdflatex")
        self.assertEqual(p.config.engine,"pdflatex")
        self.assertEqual(p.config.output("main.tex"),"out/main.pdf")
        self.assertEqual(len(p.index.data["mains"]),1)
        for bad in ('extra_args=["-shell-escape"]','extra_args=["-e"]','output_dir="../outside"',
                    'engine="sh"','main="/etc/secret.tex"'):
            conf.write_text(bad)
            with self.assertRaises(ValueError):
                self.make()

    def test_build_coalescing(self):
        app,p=self.make("--allow-build-button","--debounce",".12")
        calls=[]
        first=threading.Event()
        release=threading.Event()
        def fake(project,main,log,stop,rev):
            calls.append(time.monotonic())
            if len(calls)==1:
                log.append("streamed\n")
                first.set()
                release.wait(3)
            return {"status":"ok"}
        with mock.patch("texview_core.scheduler.build",side_effect=fake):
            app.start()
            for _ in range(8):
                app.scheduler.submit(p,"main.tex",auto=True)
                time.sleep(.01)
            self.assertFalse(first.is_set())
            self.assertTrue(first.wait(3))
            b=Browser(app);b.login("read")
            self.assertEqual(b.get("/api/log?p=paper&m=main.tex")["log"],"streamed\n")
            for _ in range(8):
                self.assertEqual(app.scheduler.submit(p,"main.tex"),"running")
                app.scheduler.submit(p,"main.tex",auto=True)
            time.sleep(.2)
            self.assertEqual(len(calls),1)
            release.set()
            until(lambda:len(calls)==2)
            time.sleep(.2)
            self.assertEqual(len(calls),2)

    def test_build_auth_and_main_only(self):
        app,p=self.make("--allow-build-button")
        b=Browser(app)
        path="/api/build?p=paper&m=main.tex"
        self.assertEqual(b.request(path,"POST")[0],401)
        b.login("read")
        self.assertEqual(b.request(path,"POST")[0],403)
        b.login("admin")
        self.assertEqual(b.request(path+"x","POST")[0],400)
        self.assertEqual(b.request("/api/build?p=paper&m=../main.tex","POST")[0],400)
        self.assertEqual(b.request(path,"POST")[0],202)

    def test_terminal_timeout_and_bounded_log(self):
        a,p=self.make("--allow-build-button")
        with mock.patch("texview_core.scheduler.build",side_effect=subprocess.TimeoutExpired(["example"],1)):
            a.start()
            a.scheduler.submit(p,"main.tex")
            until(lambda:p.builds["main.tex"]["status"]=="timeout")
        log=tv.BuildLog()
        log.append("x"*(tv.MAX_LOG+5))
        self.assertEqual(len(log.tail()["log"]),tv.MAX_LOG)
        self.assertTrue(log.tail(2)["reset"])
        self.assertEqual(len(log.tail(tv.MAX_LOG*4)["log"]),tv.MAX_LOG)
        log.append("z")
        self.assertEqual(log.tail(tv.MAX_LOG+5)["log"],"z")

    @unittest.skipUnless(shutil.which("sleep"), "system sleep unavailable")
    def test_real_timeout_reaps_own_child(self):
        started=time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired), \
                mock.patch.object(tv.subprocess,"Popen",wraps=subprocess.Popen) as popen:
            tv.run_tool(["sleep","5"],cwd=self.root,source=self.root,timeout=.35)
        self.assertLess(time.monotonic()-started,3)
        self.assertTrue(popen.call_args.kwargs["start_new_session"])

    def test_history_cannot_escape(self):
        a,p=self.make()
        foreign=self.root.parent/"other"
        foreign.mkdir()
        (self.root/".texview").symlink_to(foreign)
        with self.assertRaises(OSError):
            tv.publish(self.root,".texview/history/a.pdf",b"x",internal=True)
        self.assertFalse(list(foreign.iterdir()))
        (self.root/"out.pdf").symlink_to(foreign/"copy")
        with self.assertRaises(tv.Problem):
            tv.publish(self.root,"out.pdf",b"x")
        self.assertFalse((foreign/"copy").exists())

    def test_legacy_history(self):
        a,p=self.make()
        tv.publish(self.root,".texview/history/main_20260102_102030.pdf",b"%PDF",internal=True)
        b=Browser(a);b.login("read")
        d=b.get("/api/history?p=paper&m=main.tex")
        self.assertEqual(len(d),1)
        self.assertEqual(d[0]["kind"],"legacy")
        route="/api/version?p=paper&m=main.tex&id="
        self.assertEqual(b.request(route+d[0]["id"])[2],b"%PDF")
        self.assertEqual(b.request(route+"../../main")[0],404)

    @unittest.skipUnless(shutil.which("pdflatex"),"pdflatex unavailable")
    def test_success_failure_rebuild_and_diff(self):
        self.copy_minimal()
        app,p=self.make("--snapshot-source","--build","--engine","pdflatex","--debounce",".08")
        b=Browser(app);b.login("read")
        app.start()
        def status():
            return p.builds.get("main.tex",{}).get("status")
        until(lambda:status()=="ok",12)
        a=tv.list_history(p,"main.tex")
        self.assertEqual((len(a),a[0]["pages"]),(1,3))
        self.assertTrue(a[0]["source"])
        app.scan()
        item=b.get("/api/files?p=paper")["mains"][0]
        self.assertEqual(item["archive"],a[0]["id"])
        initial=(self.root/"main.pdf").read_bytes()
        obs=self.root/"observations.tex"
        old=obs.read_text()
        obs.write_text("one\n\\badTexviewCommand\n")
        until(lambda:status()=="failed",12)
        diag=b.get("/api/log?p=paper&m=main.tex")["diagnostics"][0]
        self.assertEqual((diag["kind"],diag["file"],diag["line"]),("Error","observations.tex",2))
        self.assertEqual(initial,(self.root/"main.pdf").read_bytes())
        self.assertEqual(len(tv.list_history(p,"main.tex")),1)
        obs.write_text(old+"Another observation.\n")
        until(lambda:status()=="ok",12)
        app.scan()
        self.assertNotEqual(initial,(self.root/"main.pdf").read_bytes())
        hist=tv.list_history(p,"main.tex")
        self.assertEqual(len(hist),2)
        params=urlencode(dict(p="paper",m="main.tex",a="observations.tex",b="observations.tex",
                              left="snap:"+hist[-1]["id"],right="snap:"+hist[0]["id"]))
        rows=b.get("/api/diff?"+params)["rows"]
        self.assertEqual(rows[-1][3],"Another observation.")

    @unittest.skipUnless(shutil.which("pdflatex"),"pdflatex unavailable")
    def test_build_rejects_external_tex_input(self):
        outside=self.root.parent/"private.tex"
        outside.write_text(r"\typeout{PRIVATE_CANARY}")
        manuscript(self.root, content="\\input{"+str(outside)+"}")
        app,p=self.make("--build","--engine","pdflatex")
        log=tv.BuildLog()
        state=tv.build(p,"main.tex",log,app.stop_event)
        self.assertEqual(state["status"],"failed")
        self.assertNotIn("PRIVATE_CANARY",log.tail()["log"])
        self.assertFalse((self.root/"main.pdf").exists())
        self.assertEqual(outside.read_text(),r"\typeout{PRIVATE_CANARY}")

    def test_chapter_revision(self):
        self.copy_minimal()
        app,p=self.make("--allow-latexdiff","--snapshot-source","--allow-build-button")
        b=Browser(app)
        b.login("admin")
        path="observations.tex"
        main="main.tex"
        chapter=self.root/path
        original=self.tex.read_bytes()
        spec={"p":"paper","m":main,"a":path,"b":path,"left":"work","right":"work"}
        if not shutil.which("latexdiff") or not shutil.which("pdflatex"):
            if not shutil.which("latexdiff"):
                self.assertFalse(b.get("/api/state")["caps"]["hasLatexdiff"])
                self.assertEqual(b.request("/api/latexdiff","POST",spec)[0],403)
            def substitute(command,**kwargs):
                folder=kwargs["source"]
                left=(folder/".texview-left.tex").read_text()
                self.assertIn(r"\documentclass",left)
                self.assertIn(r"\end{document}",left)
                return 0,left.replace(r"\begin{document}",r"\def\newmacro{}\begin{document}").encode()
            with tempfile.TemporaryDirectory() as tmp, mock.patch("texview_core.compiler.run_tool",side_effect=substitute):
                copy=Path(tmp)
                tv.copy_inputs(p,copy,main)
                tv.prepare_revision(p,main,spec,copy,copy,tv.BuildLog(),app.stop_event,time.monotonic()+5)
                self.assertIn(r"\def\newmacro{}",(copy/main).read_text())
                self.assertEqual((copy/path).read_text().strip(),chapter.read_text().strip())
        else:
            state=tv.build(p,main,tv.BuildLog(),app.stop_event)
            self.assertEqual(state["status"],"ok",state)
            oldpdf=(self.root/"main.pdf").read_bytes()
            chapter.write_text("New result.\n")
            spec["left"]="snap:"+state["version"]
            app.start()
            self.assertEqual(b.request("/api/latexdiff","POST",spec)[0],202)
            until(lambda:p.builds[main].get("status") in {"ok","failed"},30)
            self.assertEqual(p.builds[main]["status"],"ok",p.builds[main])
            self.assertEqual(tv.list_history(p,main)[0]["kind"],"revision")
            self.assertEqual((self.root/"main.pdf").read_bytes(),oldpdf)
            self.assertEqual(chapter.read_text(),"New result.\n")
        self.assertEqual(self.tex.read_bytes(),original)

    @unittest.skipUnless(shutil.which("xelatex") and shutil.which("kpsewhich"),"xelatex unavailable")
    def test_chinese_non_ascii_path_and_default_privacy(self):
        if not subprocess.run(["kpsewhich","ctexart.cls"],capture_output=True).stdout:
            self.skipTest("ctex not installed")
        self.tex.unlink()
        name="分组/中文稿.tex"
        target=self.root/name
        target.parent.mkdir()
        shutil.copyfile(EXAMPLES/"chinese/main.tex",target)
        a,p=self.make("--build","--output-dir","out")
        result=tv.build(p,name,tv.BuildLog(),a.stop_event)
        self.assertEqual(result["status"],"ok",result)
        self.assertTrue((self.root/"out/中文稿.pdf").exists())
        self.assertFalse(tv.list_history(p,name)[0]["source"])
        self.assertFalse(list((self.root/".texview").rglob("*.tex")))

    @unittest.skipUnless(shutil.which("git"),"git unavailable")
    def test_git_read_and_guard(self):
        def git(*args):
            return subprocess.run(["git","-c","user.name=Tester","-c","user.email=test@example.org",
                                   *args],cwd=self.root,capture_output=True,check=True).stdout
        git("init","-q")
        for s in ["first","second"]:
            self.tex.write_text(s)
            git("add","main.tex")
            git("commit","-qm",s)
        self.tex.write_text("uncommitted")
        a,p=self.make()
        with self.assertRaises(tv.Problem):
            tv.recent_commits(p,0)
        a,p=self.make("--allow-git")
        ids=[r["id"] for r in tv.recent_commits(p,0)["commits"]]
        revisions=["git:"+i for i in ids]
        diff=tv.source_diff(p,"main.tex","main.tex","main.tex",*reversed(revisions))
        self.assertEqual(diff["rows"],[[1,"first",1,"second"]])
        self.assertEqual(self.tex.read_text(),"uncommitted")
        with self.assertRaises(tv.Problem):
            tv.source_text(p,"main.tex","git:--help","main.tex")
        with self.assertRaises(tv.Problem):
            tv.source_text(p,"main.tex",revisions[0],"../main.tex")

    def test_diff_escape_and_disabled_latexdiff(self):
        a,p=self.make()
        b=Browser(a);b.login("admin")
        (self.root/"bad<script>.tex").write_text("<script>alert(1)</script>")
        query=urlencode(dict(p="paper",a="bad<script>.tex",b="main.tex"))
        s,_,data=b.request("/diff?"+query)
        self.assertEqual(s,200)
        self.assertNotIn(b"<script>alert",data)
        self.assertIn("<script>",b.get("/api/diff?"+query)["rows"][0][1])
        self.assertEqual(b.request("/api/latexdiff","POST",{})[0],403)
