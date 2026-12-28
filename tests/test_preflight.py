"""The marketplace checker must run on its own, from outside the skill."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import texview as tv
from support import manuscript
from test_tracking import pdf

CHECK = tv.checker_path()
SCRIPT = Path(tv.__file__).resolve()
MODULE = runpy.run_path(str(CHECK))


class PreflightTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name)
        self.project = self.tmp/"例子 space"
        self.tex = manuscript(self.project,content=r"\input{chapters/part}"+ "\n" + r"\bibliography{refs}")
        (self.project/"chapters").mkdir()
        self.part = self.project/"chapters/part.tex"
        self.part.write_text(r"\includegraphics[width=1in]{chart}"+ "\n" + r"\input{main}")
        self.image = self.project/"chart.png"
        self.image.write_bytes(b"png")
        (self.project/"refs.bib").write_text("entry")
        (self.project/"build").mkdir()
        self.pdf = self.project/"build/main.pdf"
        self.pdf.write_bytes(pdf(b"newer"))
        os.utime(self.pdf,(2_000_000_000,2_000_000_000))
        self.env = {**os.environ,"TEXVIEW_HOME":str(self.tmp/"private")}

    def check(self,*args,code=0,full=False):
        cmd = [sys.executable,"-I","-B",*([str(SCRIPT),"check"] if full else [str(CHECK)]),".",*args,"--json"]
        result = subprocess.run(cmd,cwd=self.project,env=self.env,capture_output=True,text=True,timeout=5)
        self.assertEqual(result.returncode,code,result.stderr)
        self.assertNotIn(str(self.tmp),result.stdout)
        self.assertNotIn("SECRET",result.stdout)
        self.assertFalse((self.tmp/"private").exists())
        return json.loads(result.stdout)

    def test_independent_entry_and_main_cli_identical(self):
        before={p:p.stat().st_mtime_ns for p in self.project.rglob("*")}
        data=self.check()
        self.assertEqual(data,self.check(full=True))
        self.assertEqual(data["inputs_checked"],4)
        self.assertEqual(data["pdf"]["path"],"build/main.pdf")
        self.assertEqual((data["status"],data["verdict"]),("current","pass"))
        self.assertEqual(before,{p:p.stat().st_mtime_ns for p in self.project.rglob("*")})
        os.utime(self.image,(2_000_000_001,2_000_000_001))
        changed=self.check("--main","main.tex")
        self.assertEqual(changed["status"],"stale")
        self.assertEqual(changed["newer_inputs"],["chart.png"])

    def test_missing_pending_and_pdf_only(self):
        self.pdf.unlink()
        self.assertEqual(self.check()["status"],"missing_pdf")
        self.pdf.write_bytes(b"%PDF-1.7\n")
        self.assertEqual(self.check()["status"],"incomplete_pdf")
        self.pdf.write_bytes(pdf(b"ok"))
        self.tex.write_text(r"\input{private}")
        data=self.check("--pdf","build/main.pdf")
        self.assertEqual(data["status"],"pdf_only")
        self.assertIsNone(data["main"])
        self.assertEqual(data["issues"],[])

    def test_ambiguity_never_resolved_by_recency(self):
        (self.project/"copy").mkdir()
        (self.project/"copy/main.pdf").write_bytes(pdf(b"alternative"))
        self.assertEqual(self.check()["candidates"],["build/main.pdf","copy/main.pdf"])
        manuscript(self.project,"appendix.tex")
        data=self.check()
        self.assertEqual(data["verdict"],"choose")
        self.assertEqual(data["candidates"],["appendix.tex","main.tex"])
        self.assertEqual(self.check("--main","main.tex","--pdf","copy/main.pdf")["pdf"]["path"],"copy/main.pdf")

    def test_unsafe_targets_and_references(self):
        outside=self.tmp/"elsewhere"
        outside.mkdir()
        (outside/"x.tex").write_text(r"\input{SECRET}")
        (outside/"x.pdf").write_bytes(pdf(b"SECRET"))
        (self.project/"linked").symlink_to(outside)
        (self.project/"book.pdf").symlink_to(outside/"x.pdf")
        os.link(outside/"x.pdf",self.project/"hard.pdf")
        for bad in ("../elsewhere/x.pdf","/x.pdf","linked/x.pdf","book.pdf","hard.pdf",".env.pdf","x\\book.pdf"):
            with self.subTest(bad=bad):
                self.assertEqual(self.check("--pdf",bad,code=2)["verdict"],"blocked")
        self.tex.write_text(r"\documentclass{article}"+"\n"+r"\input{linked/x}"+"\n"+r"\input{../elsewhere/x}")
        result=self.check("--main","main.tex")
        self.assertEqual(result["status"],"unknown")
        self.assertEqual(result["inputs_checked"],1)
        self.assertEqual([i["line"] for i in result["issues"]],[2,3])

    def test_untrusted_source_and_markdown(self):
        self.tex.write_text(r"""\documentclass{article}
% \input{not-read}
\newcommand{\unused}{\input{SECRET}}
\begin{verbatim}
\input{SECRET}
\end{verbatim}
\input{part-missing}""")
        data=self.check()
        self.assertTrue(data["partial"])
        self.assertEqual(data["issues"][-1]["line"],7)
        self.assertEqual(data["issues"][-1]["input"],"part-missing")
        safe=MODULE["quoted"]("``<script>")
        self.assertTrue(safe.startswith("``` "))

    def test_log_is_explicit_and_content_redacted(self):
        (self.project/"main.log").write_text(r"""! Undefined control sequence SECRET
l.23 private material
LaTeX Warning: Citation 'SECRET' undefined on input line 25.
Reference 'SECRET' undefined on line 40.
Overfull \hbox at lines 12--13
Underfull \hbox at lines 46--50
! Package fontspec Error: The font "SECRET" cannot be found.""")
        self.assertIsNone(self.check()["log"])
        report=self.check("--log","main.log")
        self.assertEqual(report["verdict"],"review")
        self.assertEqual(report["log"]["samples"][0]["source_line_hint"],23)
        self.assertEqual(report["log"]["counts"],{k:1 for k in (
            "error","overfull","underfull","missing_font","missing_citation","undefined_reference")})

    def test_stale_log_and_error_log_cannot_give_clearance(self):
        log=self.project/"main.log"
        log.write_text("No messages here")
        os.utime(log,(1,1))
        result=self.check("--log","main.log")
        self.assertEqual((result["status"],result["verdict"]),("current","review"))
        self.assertIn("predates",result["next"])
        log.write_text("! Emergency stop. SECRET")
        os.utime(log,(2_000_000_000,2_000_000_000))
        result=self.check("--log","main.log")
        self.assertEqual((result["status"],result["verdict"]),("current","review"))
        self.assertIn("first error",result["next"])

    def test_verbatim_is_never_followed_as_manuscript_input(self):
        (self.project/"demo.tex").write_text(
            r"\begin{lstlisting}\documentclass{demo}\end{lstlisting}")
        self.assertEqual(self.check()["status"],"current")
        self.tex.write_text(r"\documentclass{article}"+"\n"+r"\begin{minted}{latex}"*12000+
                            "\n"+r"\input{SECRET}")
        result=self.check()
        self.assertEqual(result["status"],"unknown")
        self.assertEqual(result["issues"][0]["reason"],"unterminated_environment")

    def test_missing_selected_pdf_handoff_preserves_path(self):
        data=self.check("--main","main.tex","--pdf","exports/final.pdf")
        self.assertEqual((data["status"],data["verdict"]),("missing_pdf","blocked"))
        self.assertIn("exports/final.pdf",MODULE["markdown"](data))

    def test_trial_and_translated_markdown_use_same_evidence(self):
        trial=CHECK.parents[1]
        args=[sys.executable,"-I","-B",str(CHECK),"examples","--main","trial.tex"]
        def text(*opts):
            return subprocess.check_output([*args,*opts],env=self.env,cwd=trial,text=True,timeout=5)
        english,chinese=text(),text("--lang","zh")
        self.assertIn("Hold the export",english)
        self.assertIn("暂缓交付",chinese)
        for item in ("trial.tex:5","trial.tex:6","methods","plots/flow.png"):
            self.assertIn(item,english)
            self.assertIn(item,chinese)
        self.assertEqual(text("--json"),text("--json","--lang","zh"))
        self.assertEqual(set(MODULE["NEXT"]),set(MODULE["NEXT_ZH"]))

    def test_limits_do_not_create_a_false_pass(self):
        fd=os.open(self.project,os.O_RDONLY|os.O_DIRECTORY)
        self.addCleanup(os.close,fd)
        cls=MODULE["Preflight"]
        for name in ("ENTRIES","INPUTS","MAX_SOURCE"):
            with patch.dict(cls.run.__globals__,{name:1}):
                data=cls(fd).run()
                self.assertTrue(data["partial"])
                self.assertNotEqual(data["verdict"],"pass")

    def test_doctor_never_accesses_live_project_or_returns_secrets(self):
        with patch.object(tv,"management_home",side_effect=AssertionError):
            import contextlib
            import io
            output=io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(tv.main(["doctor","--json"]),0)
            data=json.loads(output.getvalue())
        self.assertTrue(data["ok"])
        self.assertEqual(data["version"],MODULE["VERSION"])
        self.assertIn("pdfjs",data["checks"])
        self.assertNotIn("token",output.getvalue())
        self.assertFalse((self.tmp/"private").exists())
