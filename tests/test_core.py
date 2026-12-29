import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

import texview as tv
from support import Browser, application, manuscript


class ProjectTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name).resolve()
        self.root=self.tmp/"paper"
        self.root.mkdir()
        self.tex=manuscript(self.root)

    def test_discovery_recurses_and_skips_comments_and_history(self):
        manuscript(self.root,"rev/src/draft.tex")
        manuscript(self.root,".texview/history/x.tex")
        manuscript(self.root,"node_modules/other.tex")
        (self.root/"chapter.tex").write_text("% \\documentclass{article}\nBody")
        d=tv.discover(self.root)
        self.assertEqual({m["path"] for m in d["mains"]},{"main.tex","rev/src/draft.tex"})
        self.assertEqual(len(d["sources"]),3)
        self.assertTrue(all(not m["pdf"] and not m["stale"] for m in d["mains"]))

    def test_same_directory_precedes_latest_recursive_match(self):
        for i,path in enumerate(["out/main.pdf","out/deep/draft/main.pdf"]):
            p=self.root/path
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(b"%PDF")
            os.utime(p,(200+i,200+i))
        main=tv.discover(self.root)["mains"][0]
        self.assertEqual(main["pdf"],"out/deep/draft/main.pdf")
        self.assertTrue(main["stale"])
        pdf=self.root/"main.pdf"
        pdf.touch()
        os.utime(pdf,ns=(100,100))
        self.assertEqual(tv.discover(self.root)["mains"][0]["pdf"],"main.pdf")
        os.utime(self.tex,ns=(99,99))
        self.assertFalse(tv.discover(self.root)["mains"][0]["stale"])

    def test_recursive_chapters_and_ambiguous_pdf(self):
        manuscript(self.root, content=r"\input{section/a}")
        chapter=self.root/"section"
        chapter.mkdir()
        (chapter/"a.tex").write_text(r"\include{section/b} % \input{ignored}")
        (chapter/"b.tex").write_text(r"\input{section/a}")
        manuscript(self.root,"other/main.tex")
        pdf=self.root/"other/main.pdf"
        pdf.write_bytes(b"%PDF")
        for item in (self.tex,chapter/"a.tex",chapter/"b.tex"):
            os.utime(item,(100,100))
        os.utime(pdf,(200,200))
        (self.root/"ignored.tex").write_text("unrelated")
        app=application(self.root)
        def main():
            app.scan()
            return next(m for m in app.project("paper").index.data["mains"] if m["path"]=="main.tex")
        self.assertEqual(main()["pdf"],"other/main.pdf")
        self.assertTrue(main()["ambiguous"])
        self.assertFalse(main()["stale"])
        os.utime(chapter/"b.tex",(300,300))
        self.assertTrue(main()["stale"])

    def test_index_rechecks_in_place_edits_and_is_bounded(self):
        idx=tv.Index(self.root)
        idx.update()
        old=idx.rev
        with mock.patch("texview_core.manuscripts.discover",side_effect=AssertionError):
            idx.update()
        self.tex.write_text("plain text")
        idx.update()
        self.assertGreater(idx.rev,old)
        self.assertEqual(idx.data["mains"],[])
        for n in range(10):
            (self.root/f"p{n}.pdf").touch()
        d=tv.discover(self.root,limit=4)
        self.assertTrue(d["partial"])
        self.assertLessEqual(len(d["pdfs"]),4)

    def test_read_only_no_program_no_project_writes(self):
        before=list(self.root.rglob("*"))
        with mock.patch.object(tv.subprocess,"Popen",side_effect=AssertionError):
            a=application(self.root)
            b=Browser(a);b.login("admin")
            b.get("/api/files?p=paper")
            self.assertEqual(b.request("/api/build?p=paper&m=main.tex","POST")[0],403)
        self.assertEqual(before,list(self.root.rglob("*")))

    def test_duplicate_project_basenames(self):
        other=self.tmp/"other"/"paper"
        manuscript(other)
        a=application(self.root,other)
        self.assertEqual([p.name for p in a.snapshot()],["paper","paper_"])

    def test_symlink_and_traversal(self):
        outside=self.tmp/"private"
        manuscript(outside)
        (outside/"main.pdf").write_bytes(b"private")
        (self.root/"main.pdf").symlink_to(outside/"main.pdf")
        (self.root/"link").symlink_to(outside,target_is_directory=True)
        (self.root/"out.tex").symlink_to(outside/"main.tex")
        (self.root/"loop.tex").symlink_to("loop.tex")
        escaped=tv.discover(self.root)
        self.assertIsNone(escaped["mains"][0]["pdf"])
        self.assertEqual([m["path"] for m in escaped["mains"]],["main.tex"])
        b=Browser(application(self.root));b.login("read")
        for path in ["../private/main.tex","%2e%2e/private/main.tex","%2Fetc%2Fpasswd",
                     "link/main.tex","main.pdf","out.tex","loop.tex","%00.tex","a%5c..%5cprivate",
                     ".texview/config.toml",".git/config","main.tex/../main.tex"]:
            with self.subTest(path=path):
                self.assertEqual(b.request("/f/paper/"+path)[0],404)
        self.assertEqual(b.request("/diff?p=paper&a=out.tex&b=main.tex")[0],404)
        (self.root/"in.tex").symlink_to(self.tex)
        self.assertEqual(b.request("/src/paper/in.tex")[0],200)

    def test_paths_with_unicode_and_special_chars(self):
        name="汉 字+&?#.tex"
        manuscript(self.root,name)
        b=Browser(application(self.root));b.login("read")
        code,h,data=b.request("/src/paper/"+quote(name))
        self.assertEqual((code,data),(200,(self.root/name).read_bytes()))
        self.assertTrue(h["Content-Type"].startswith("text/plain"))


class HTTPTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name)/"p"
        manuscript(self.p)
        (self.p/"main.pdf").write_bytes(b"0123456789")
        self.a=application(self.p)
        self.b=Browser(self.a)
        self.url="/f/p/main.pdf"

    def test_random_token_and_explicit_anonymous(self):
        default=tv.options(["serve",str(self.p)])
        self.assertTrue(default.token)
        self.assertNotEqual(default.token,tv.options(["serve",str(self.p)]).token)
        anon=tv.App(tv.options(["serve",str(self.p),"--no-token"]))
        self.assertEqual(Browser(anon).request("/api/state")[0],200)

    def test_auth_cookie_ticket_and_logout(self):
        for url in ["/","/?token=bad","/?token=admin","/api/state","/api/projects","/static/app.js",self.url]:
            self.assertEqual(self.b.request(url)[0],401,url)
        _,headers,login=self.b.request("/?token=expired-link")
        self.assertIn("nonce-",headers["Content-Security-Policy"])
        self.assertIn(b"history.replaceState",login)
        self.assertNotIn(b"expired-link",login)
        self.assertNotIn(b"{{nonce}}",login)
        status,h,_=self.b.request("/?token=read")
        self.assertEqual(status,200)
        self.assertIn("HttpOnly",h["Set-Cookie"])
        self.assertIn("SameSite=Strict",h["Set-Cookie"])
        self.assertNotIn("read",h["Set-Cookie"])
        self.assertEqual(self.b.get("/api/projects"),["p"])
        self.assertEqual(self.b.request("/api/logout","POST")[0],403)
        self.b.csrf=self.b.get("/api/state")["csrf"]
        self.assertEqual(self.b.request("/api/logout","POST")[0],200)
        self.assertEqual(self.b.request(self.url)[0],401)
        ticket=self.a.auth.ticket()
        self.assertEqual(self.b.request("/?ticket="+ticket)[0],200)
        self.assertEqual(Browser(self.a).request("/?ticket="+ticket)[0],401)

    def test_mime_csrf_and_pdf_only(self):
        self.b.login("admin")
        status,h,_=self.b.request("/")
        self.assertEqual(status,200)
        self.assertEqual(h["X-Content-Type-Options"],"nosniff")
        self.assertIn("default-src 'none'",h["Content-Security-Policy"])
        self.assertEqual(self.b.request("/api/logout","POST",headers={"Origin":"http://elsewhere.test"})[0],403)
        for ext in ["md","tex","log"]:
            (self.p/f"story.{ext}").write_text("<script>alert(1)</script>")
            s,h,_=self.b.request("/f/p/story."+ext)
            self.assertEqual(s,200)
            self.assertIn("text/plain",h["Content-Type"])
        b=Browser(application(self.p,extra=["--pdf-only"]))
        b.login("read")
        self.assertEqual(b.request("/f/p/story.md")[0],403)
        self.assertEqual(b.request("/src/p/main.tex")[0],403)
        self.assertEqual(b.get("/api/files?p=p")["sources"],[])
        self.assertEqual(b.request(self.url)[0],200)

    def test_ranges(self):
        self.b.login("read")
        s,h,data=self.b.request(self.url)
        self.assertEqual((s,data),(200,b"0123456789"))
        self.assertEqual(h["Accept-Ranges"],"bytes")
        for spec,expected in [("0-2",b"012"),("8-33",b"89"),("-2",b"89"),("2-",b"23456789"),("-25",data)]:
            s,h2,d=self.b.request(self.url,headers={"Range":"bytes="+spec})
            self.assertEqual((s,d),(206,expected))
            self.assertEqual(int(h2["Content-Length"]),len(expected))
            self.assertTrue(h2["Content-Range"].endswith("/10"))
        for spec in ["22-23","10-","-0","3-1","bad"]:
            s,h2,d=self.b.request(self.url,headers={"Range":"bytes="+spec})
            self.assertEqual(s,416)
            self.assertEqual(h2["Content-Range"],"bytes */10")
        self.assertEqual(self.b.request(self.url,"HEAD")[2],b"")
        self.assertEqual(self.b.request(self.url,headers={"If-None-Match":h["ETag"]})[0],304)
        self.assertEqual(self.b.request(self.url,headers={"If-Match":'"bad"'})[0],412)
        self.assertEqual(self.b.request(self.url,headers={"Range":"bytes=1-3","If-Range":'"old"'})[0],200)

    def test_offline_assets(self):
        self.b.login("read")
        for name in ["app.js","style.css","reading.js","reading.css","paper-layout.js","figures.js","figures.css",
                     "annotations.css","annotations.js","marks.js","figure-notes.js","language.js",
                     "feedback.js","records.js","reader.js","worker.mjs","vendor/pdfjs/pdf.mjs","vendor/pdfjs/pdf.worker.mjs",
                     "vendor/pdfjs/wasm/openjpeg.wasm","vendor/pdfjs/cmaps/Adobe-Japan1-UCS2.bcmap.br"]:
            s,h,d=self.b.request("/static/"+name)
            self.assertEqual(s,200,name)
            self.assertGreater(len(d),0)
        vendor=tv.STATIC/"vendor/pdfjs"
        for line in (vendor/"SHA256SUMS").read_text().splitlines():
            sha,name=line.split("  ",1)
            self.assertEqual(hashlib.sha256((vendor/name).read_bytes()).hexdigest(),sha)
        for f in [*tv.STATIC.glob("*.js"),*tv.STATIC.glob("*.html"),*tv.STATIC.glob("*.css")]:
            self.assertNotIn("https://",f.read_text(),str(f))
