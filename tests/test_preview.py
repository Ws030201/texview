"""The Agent's shortcut can only share the requested paper and literal graphics."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlencode

import texview as tv
from support import Browser, application, manuscript
from test_tracking import pdf as sample_pdf


class Preview(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work=Path(tmp.name).resolve()
        self.root=self.work/"paper"
        self.tex=manuscript(self.root,"main.tex",r"""
\graphicspath{{images/}{figures/}}
\input{chapters/test}
\begin{figure*}
  \includegraphics*[width=.8\textwidth,page=2]{curves}
  \caption[Short]{A \textbf{second} graph with 20\% gain. \label{fig:test}}
\end{figure*}
% \includegraphics{private.jpg}
\begin{verbatim}\includegraphics{private.jpg}\end{verbatim}
""")
        chapter=self.root/"chapters"/"test.tex"
        chapter.parent.mkdir()
        chapter.write_text(r"""\begin{figure}
\includegraphics [width={.5\linewidth}] {图 一}
\caption{<script>Example</script>}
\label{fig:one}
\end{figure}
\input{main} % cycle
""")
        self.images=self.root/"images"
        self.images.mkdir()
        self.png=self.images/"图 一.png"
        self.png.write_bytes(b"\x89PNG\r\n\x1a\nabc")
        self.curve=self.images/"curves.pdf"
        self.curve.write_bytes(b"%PDF-1.4\ncurves")
        self.private=self.root/"private.pdf"
        self.private.write_bytes(sample_pdf(b"hidden"))
        (self.root/"private.jpg").write_bytes(b"\xff\xd8\xff\xfa")
        self.pdf=self.root/"main.pdf"
        self.pdf.write_bytes(sample_pdf(b"manuscript"))
        self.home=self.work/"preferences"
        env=mock.patch.dict(os.environ,{"TEXVIEW_HOME":str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        self.args=["preview",str(self.root),"--bind","127.0.0.1","--detach","--json"]

    def preview(self,*flags):
        app=tv.App(tv.options([*self.args,*flags]))
        self.addCleanup(app.close)
        app.scan()
        return app

    def login(self,app):
        b=Browser(app)
        b.login(app.args.token)
        return b

    @staticmethod
    def url(f):
        return "/api/figure?"+urlencode({"p":"paper","m":"main.tex","id":f["id"],"v":f.get("v","")})

    def test_only_this_paper_ignore_global_preferences_no_writes(self):
        self.home.mkdir()
        (self.home/"config.toml").write_text('projects=["/not/a/real/project"]\ntoken="existing"\nadmin_token="root"\n')
        before=list(self.root.rglob("*"))
        with mock.patch.object(tv.subprocess,"Popen",side_effect=AssertionError):
            app=self.preview()
            self.assertIsNone(app.args.admin_token)
            self.assertNotEqual(app.args.token,"existing")
            self.assertEqual(len(app.snapshot()),1)
            b=self.login(app)
            data=b.get("/api/files?p=paper")
            self.assertEqual(data["sources"]+data["docs"],[])
            self.assertEqual([x["path"] for x in data["pdfs"]],["main.pdf"])
            self.assertEqual(b.request("/f/paper/main.pdf")[2],self.pdf.read_bytes())
            for path in ["/f/paper/private.pdf","/f/paper/images/curves.pdf","/src/paper/main.tex",
                         "/f/paper/chapters/test.tex","/api/log?p=paper&m=main.tex",
                         "/api/history?p=paper","/api/version?p=paper&m=main.tex&id=a",
                         "/api/commits?p=paper","/diff?p=paper&a=main.tex&b=main.tex"]:
                self.assertIn(b.request(path)[0],(403,404),path)
            self.assertEqual(b.get("/api/history?p=paper&m=main.tex"),[])
            self.assertEqual(b.request("/api/build","POST",{})[0],403)
            self.assertEqual(before,list(self.root.rglob("*")))

    def test_nested_illustrations_caption_page_and_range(self):
        app=self.preview()
        b=self.login(app)
        a,c=b.get("/api/files?p=paper")["mains"][0]["figures"]
        self.assertEqual((a["path"],a["label"],a["caption"]),("images/图 一.png","fig:one","<script>Example</script>"))
        self.assertNotIn("source",a)
        self.assertEqual((c["kind"],c["page"],c["caption"],c["label"]),
                         ("pdf",2,"A second graph with 20% gain.","fig:test"))
        self.assertEqual(Browser(app).request(self.url(a))[0],401)
        status,headers,content=b.request(self.url(a))
        self.assertEqual((status,headers["Content-Type"],content),(200,"image/png",self.png.read_bytes()))
        self.assertEqual(headers["X-Content-Type-Options"],"nosniff")
        status,headers,content=b.request(self.url(c),headers={"Range":"bytes=0-4"})
        self.assertEqual((status,headers["Content-Type"],content),(206,"application/pdf",b"%PDF-"))
        for path in ("private.jpg","..%2Fprivate.jpg","x",c["id"]+"&m=secret.tex"):
            self.assertNotEqual(b.request("/api/figure?p=paper&m=main.tex&id="+path)[0],200)

    def test_replacement_marks_stale_missing_and_return(self):
        app=self.preview("--main","main.tex")
        project=app.project("paper")
        b=self.login(app)
        one=lambda:b.get("/api/files?p=paper")["mains"][0]
        old=one()["figures"][0]
        previous=app.state_hash()
        self.assertFalse(one()["stale"])
        self.png.write_bytes(b"\x89PNG\r\n\x1a\nxyz")
        os.utime(self.png,ns=(1,self.pdf.stat().st_mtime_ns+100000000))
        self.assertEqual(b.request(self.url(old))[0],412)
        app.scan()
        self.assertNotEqual(previous,app.state_hash())
        self.assertTrue(one()["stale"])
        self.assertNotEqual(old["v"],one()["figures"][0]["v"])
        self.png.unlink()
        app.scan()
        self.assertEqual(tv.preview_status(project)["missing_figures"],1)
        self.png.write_bytes(b"\x89PNG\r\n\x1a\nnew")
        app.scan()
        self.assertEqual(one()["figures"][0]["kind"],"image")
        self.assertEqual(tv.preview_status(project)["missing_figures"],0)

    def test_symlinks_escape_and_mime_confusion(self):
        b=self.login(self.preview())
        fig=b.get("/api/files?p=paper")["mains"][0]["figures"][0]
        outside=self.work/"external.png"
        outside.write_bytes(self.png.read_bytes())
        self.png.unlink()
        self.png.symlink_to(outside)
        self.assertEqual(b.request(self.url(fig))[0],404)
        b.app.scan()
        self.assertEqual(b.get("/api/files?p=paper")["mains"][0]["figures"][0]["kind"],"missing")
        self.png.unlink()
        self.png.write_bytes(b"<svg onload='alert(1)'>")
        b.app.scan()
        fig=b.get("/api/files?p=paper")["mains"][0]["figures"][0]
        self.assertEqual(b.request(self.url(fig))[0],415)
        self.pdf.unlink()
        self.pdf.symlink_to(outside)
        self.assertEqual(b.request("/f/paper/main.pdf")[0],404)
        for path in ["../external.png","./private.pdf","../main.pdf","/etc/passwd",".hidden/output.pdf"]:
            with self.assertRaises(ValueError):
                self.preview("--pdf",path)

    def test_pdf_only_and_full_serve_keep_old_scopes(self):
        for flags,allowed in [([],True),(["--pdf-only"],False)]:
            app=application(self.root,extra=flags)
            self.addCleanup(app.close)
            b=self.login(app)
            graphics=b.get("/api/files?p=paper")["mains"][0]["figures"]
            self.assertEqual(bool(graphics),allowed)
            private=app.project("paper").index.data["mains"][0]["figures"][0]
            self.assertEqual(b.request(self.url(private))[0],200 if allowed else 403)
            self.assertEqual(b.request("/api/pair","POST",{})[0],403)

    def test_custom_output_missing_and_later_generated(self):
        with mock.patch("texview_core.files.walk",side_effect=AssertionError("unnecessary full scan")):
            app=self.preview("--main","main.tex","--pdf","build/job.pdf")
            project=app.project("paper")
            b=self.login(app)
            self.assertEqual(tv.preview_status(project)["status"],"missing")
            self.assertEqual(b.request("/f/paper/main.pdf")[0],404)
            path=self.root/"build"/"job.pdf"
            path.parent.mkdir()
            path.write_bytes(sample_pdf(b"the job"))
            app.scan()
            self.assertEqual(tv.preview_status(project)["status"],"ready")
            self.assertEqual(tv.preview_status(project)["pdf"],"build/job.pdf")
            self.assertEqual(b.request("/f/paper/build/job.pdf")[2],path.read_bytes())
            self.assertEqual(b.request("/f/paper/main.pdf")[0],404)
            self.assertEqual(tv.preview_status(project)["figures"],2)

    def test_single_fallback_ambiguity_and_never_switch_to_another_main(self):
        self.pdf.unlink()
        app=self.preview()
        status=lambda:tv.preview_status(app.project("paper"))
        self.assertEqual(status()["status"],"missing")
        out=self.root/"out"
        out.mkdir()
        (out/"main.pdf").write_bytes(sample_pdf(b"fallback"))
        app.scan()
        self.assertEqual(status()["pdf"],"out/main.pdf")
        manuscript(out)
        app.scan()
        self.assertEqual(status()["status"],"ambiguous")
        self.assertFalse(app.project("paper").index.data["pdfs"])
        with self.assertRaisesRegex(ValueError,"--main"):
            self.preview()
        focused=self.preview("--main","main.tex","--pdf","out/main.pdf")
        self.assertEqual(tv.preview_status(focused.project("paper"))["pdf"],"out/main.pdf")
        self.tex.unlink()
        focused.scan()
        self.assertFalse(focused.project("paper").index.data["pdfs"])

    def test_project_selection_key_binds_mode_and_paper(self):
        app=self.preview()
        key=app.preview_key
        self.assertTrue(key)
        self.assertEqual(key,self.preview("--main","main.tex").preview_key)
        for flags in [("--track-pdf",),("--pdf","private.pdf"),("--port","38516")]:
            self.assertNotEqual(key,self.preview(*flags).preview_key)
        for flag in ("--no-token","--build","--allow-git","--allow-build-button","--allow-latexdiff"):
            with self.assertRaises(SystemExit),contextlib.redirect_stderr(io.StringIO()):
                tv.options([*self.args,flag])
        with mock.patch.dict(os.environ,{"SSH_CONNECTION":"10.1.1.1 22 192.168.10.25 2222"}):
            args=tv.options(["preview",str(self.root),"--detach"])
            self.assertEqual(args.bind,"192.168.10.25")
        with mock.patch.dict(os.environ,{"SSH_CONNECTION":""}),mock.patch("texview_core.settings.lan_ip",return_value="8.8.8.8"):
            self.assertEqual(tv.lan_preview_ip(),"127.0.0.1")

    def test_targeted_links_share_same_listener_and_identity(self):
        ordinary=self.preview()
        key=ordinary.preview_key
        for flag,value,fragment in (("--page","8","#page=8"),("--figure","fig:test","#figure=fig%3Atest"),
                                    ("--find","hello & Δ?#","#find=hello+%26+%CE%94%3F%23")):
            app=self.preview(flag,value)
            self.assertEqual(app.preview_key,key)
            self.assertEqual(app.preview_seed,ordinary.preview_seed)
            control=tv.Control(app,27444)
            info=control.info(True)
            with contextlib.redirect_stdout(io.StringIO()) as output:
                tv.show_preview(info,True,True,app.args.fragment)
            result=json.loads(output.getvalue())
            self.assertEqual(result["url"],info["url"]+fragment)
            self.assertEqual(result["paper_url"],info["url"])
            self.assertEqual(result["figures_url"],info["url"]+"#figures")
            self.assertNotIn("#",control.info(True)["url"])
        for flags in [("--page","0"),("--page","20001"),("--figure",""),("--find","   "),
                      ("--find","a"*181),("--page","2","--figure","foo"),("--figure","a\nb")]:
            with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                tv.options([*self.args,*flags])
        with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            tv.options(["serve",str(self.root),"--page","3"])

    def test_first_targeted_launch_pins_paths_and_discards_search_text(self):
        app=self.preview("--main","main.tex","--pdf","output/custom name.pdf",
                         "--find","a private passage","--track-pdf","--port","27654")
        info={**tv.Control(app,27654).info(True),"reused":False}
        with mock.patch("texview_core.cli.query_instance",side_effect=tv.NoInstance()), \
             mock.patch.object(tv.subprocess,"run") as start, \
             contextlib.redirect_stdout(io.StringIO()) as printed:
            start.return_value.returncode=0
            start.return_value.stdout=json.dumps(info).encode()
            self.assertEqual(tv.preview_session(app.args,app),0)
        command=start.call_args.args[0]
        self.assertNotIn("a private passage",command)
        self.assertNotIn("--find",command)
        self.assertNotIn(app.args.token," ".join(command))
        child=tv.options(command[command.index("preview"):])
        self.assertTrue(child.track_pdf and child.detach and child.json)
        self.assertEqual((child.main,child.pdf,child.bind,child.port),
                         ("main.tex","output/custom name.pdf","127.0.0.1",27654))
        result=json.loads(printed.getvalue())
        self.assertEqual(result["url"],result["paper_url"]+"#find=a+private+passage")
        self.assertFalse(result["reused"])
        self.assertFalse((self.root/".texview").exists())

    def test_phone_ticket_only_accepts_visible_targets(self):
        app=self.preview()
        app.args.bind="192.168.10.25"
        tv.Control(app,25477)
        b=self.login(app)
        ident=b.get("/api/files?p=paper")["mains"][0]["figures"][0]["id"]
        with mock.patch("texview_core.http.qr_matrix",return_value=[[1]]) as matrix:
            status,_,_=b.request("/api/pair","POST",{"page":4,"offset":320,"column":"right","figure":ident})
            self.assertEqual(status,200)
            self.assertTrue(matrix.call_args[0][0].endswith("#page=4&offset=320&column=right&figure="+ident))
        for bad in ({"offset":1001},{"offset":True},{"column":"whole"},{"figure":"../private.pdf"},
                    {"figure":{}},{"figure":"unrelated"}):
            self.assertIn(b.request("/api/pair","POST",bad)[0],(400,404))
        self.assertEqual(len(app.auth.tickets),1)

    def test_preview_status_and_qr_ticket(self):
        app=self.preview()
        self.assertEqual(self.login(app).request("/api/pair","POST",{"page":3})[0],403)
        app.args.bind="192.168.10.25"
        ctrl=tv.Control(app,43077)
        info=ctrl.answer("preview")
        self.assertEqual((info["main"],info["pdf"],info["figures"],info["status"]),("main.tex","main.pdf",2,"ready"))
        self.assertIn("?token=",info["url"])
        self.assertNotIn("?token=",ctrl.answer("status")["url"])
        b=self.login(app)
        with mock.patch("texview_core.http.qr_matrix",return_value=[[1]]) as matrix:
            code,_,blob=b.request("/api/pair","POST",{"page":3},{"Host":"untrusted.example"})
        self.assertEqual((code,json.loads(blob)["page"]),(200,3))
        url=matrix.call_args[0][0]
        self.assertTrue(url.startswith("http://192.168.10.25:43077/?ticket="))
        self.assertTrue(url.endswith("#page=3"))
        self.assertNotIn(app.args.token,url)
        path="/?"+url.split("?")[1].split("#")[0]
        self.assertEqual(Browser(app).request(path)[0],200)
        self.assertEqual(Browser(app).request(path)[0],401)
        self.assertEqual(b.request("/api/pair","POST",{"page":-1})[0],400)
        b.csrf=""
        self.assertEqual(b.request("/api/pair","POST",{})[0],403)

    def test_unsupported_and_literal_graphics_only(self):
        manuscript(self.root,content=r"""
\includegraphics{../outside}
\includegraphics{/etc/passwd}
\includegraphics{\variable}
\includegraphics{.hidden/secret.png}
\includegraphics{figure.svg}
\includegraphics{missing}
\includegraphics{private.jpg}
""")
        (self.root/"figure.svg").write_text("<svg/>")
        b=self.login(self.preview())
        figs=b.get("/api/files?p=paper")["mains"][0]["figures"]
        self.assertEqual([f["kind"] for f in figs],["unsupported","missing","image"])
        self.assertEqual(b.request(self.url(figs[0]))[0],404)
        self.assertEqual(b.request(self.url(figs[2]))[0],200)

    def test_literal_references_ignore_definitions_and_prefer_declared_paths(self):
        sub=self.root/"paper"
        (sub/"figures").mkdir(parents=True)
        (self.root/"curve.pdf").write_bytes(sample_pdf(b"unrelated"))
        (sub/"figures/curve.pdf").write_bytes(sample_pdf(b"correct"))
        manuscript(sub,content=r"""
\newcommand{\private}{\includegraphics{../private.pdf}}
\newcommand*\more[1][Default]{\includegraphics{../private.pdf}}
\def\another#1{\includegraphics{../private.pdf}}
\NewDocumentCommand{\privateFigure}{o m}{\includegraphics{../private.pdf}}
\newenvironment{test}{\includegraphics{../private.pdf}}{\includegraphics{../private.pdf}}
\iffalse \includegraphics{../private.pdf}\fi
\graphicspath{{figures/}}
\includegraphics{curve}
\includegraphics{\unknownMacro}
\begin{figure}\caption{Drawing in TikZ.}\end{figure}
\begin{table*}\caption{Table title.}\label{tab:x}\end{table*}
""")
        app=self.preview("--main","paper/main.tex","--pdf","main.pdf")
        b=self.login(app)
        row=b.get("/api/files?p=paper")["mains"][0]
        self.assertEqual([f["kind"] for f in row["figures"]],["pdf","inline","table"])
        self.assertEqual(row["figures"][0]["path"],"paper/figures/curve.pdf")
        self.assertTrue(row["partialFigures"])
        self.assertNotIn("private.pdf",str(row))
        summary=tv.preview_status(app.project("paper"))
        self.assertEqual((summary["figures"],summary["tables"]),(2,1))

    def test_empty_and_half_written_output_is_not_ready(self):
        app=self.preview()
        b=self.login(app)
        for content in (b"",b"%PDF-1.7\nunfinished",b"wrong type"):
            self.pdf.write_bytes(content)
            app.scan()
            self.assertEqual(tv.preview_status(app.project("paper"))["status"],"pending")
            self.assertEqual(b.request("/f/paper/main.pdf")[0],404)
            self.assertTrue(b.get("/api/files?p=paper")["pendingPdf"])
        self.pdf.write_bytes(sample_pdf(b"new"))
        app.scan()
        self.assertEqual(tv.preview_status(app.project("paper"))["status"],"ready")
        self.assertEqual(b.request("/f/paper/main.pdf")[2],self.pdf.read_bytes())

    def test_history_is_scoped_even_when_tracking(self):
        app=self.preview("--track-pdf")
        p=app.project("paper")
        tv.publish(self.root,".texview/history/main_20261227_121212.pdf",sample_pdf(b"unknown"),internal=True)
        # The old stem-only snapshot has no verifiable path within a multi-paper project.
        b=self.login(app)
        self.assertEqual(b.get("/api/history?p=paper&m=main.tex"),[])
        self.assertEqual(b.request("/api/version?p=paper&m=main.tex&id=main_20261227_121212")[0],404)
        self.assertEqual(b.request("/api/history?p=paper&m=other/main.tex")[0],404)
        selected=p.index.data["pdfs"][0]
        key=tv.capture_pdf(p,"main.tex","main.pdf",selected["v"],app.stop_event)
        self.assertEqual([x["id"] for x in b.get("/api/history?p=paper&m=main.tex")],[key])
        self.assertEqual(b.request("/api/version?p=paper&m=main.tex&id="+key)[2],self.pdf.read_bytes())
        other=self.login(self.preview())
        self.assertEqual(other.get("/api/history?p=paper&m=main.tex"),[])
        self.assertEqual(other.request("/api/version?p=paper&m=main.tex&id="+key)[0],404)

    def test_large_gallery_is_bounded(self):
        manuscript(self.root,content=r"\includegraphics{private.jpg}"*400)
        app=self.preview("--main","main.tex","--pdf","main.pdf")
        summary=tv.preview_status(app.project("paper"))
        self.assertEqual(summary["figures"],256)
        self.assertTrue(summary["partial_figures"])

    def test_credential_is_only_in_agent_open_output(self):
        app=self.preview()
        control=tv.Control(app,27555)
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            tv.show_preview(control.info(True),True,True)
        response=json.loads(stdout.getvalue())
        self.assertEqual(response["figures_url"],response["url"]+"#figures")
        self.assertTrue(response["reused"])
        self.assertNotIn(app.args.token,str(control.info()))
        with mock.patch("texview_core.cli.query_instance",side_effect=tv.NoInstance()), \
             mock.patch("texview_core.cli.detached",side_effect=AssertionError("must not start on close")):
            args=tv.options(["--close" if s=="--detach" else s for s in self.args])
            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                tv.preview_session(args,tv.App(args))
            self.assertFalse(json.loads(stdout.getvalue())["stopping"])

    def test_standalone_pdf_and_project_config(self):
        (self.root/".texview.toml").write_text('[build]\nmain="main.tex"\noutput_dir="publish"\n')
        app=self.preview()
        self.assertEqual(app.project("paper").paper,tv.Paper("main.tex","publish/main.pdf"))
        only=self.work/"single"
        only.mkdir()
        (only/"output.pdf").write_bytes(self.pdf.read_bytes())
        with contextlib.chdir(only):
            a=tv.App(tv.options(["preview","--bind","127.0.0.1","--detach"]))
            self.addCleanup(a.close)
            a.scan()
            self.assertEqual(tv.preview_status(a.project("single"))["pdf"],"output.pdf")
            self.assertEqual(tv.preview_status(a.project("single"))["figures"],0)
