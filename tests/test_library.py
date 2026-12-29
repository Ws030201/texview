"""Project library integration, isolated to a temporary user and publication tree."""
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import urlencode
import zipfile

import texview as tv
from support import Browser, manuscript
from test_tracking import pdf
from tools import library_launcher


class Shelf(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work=Path(temp.name).resolve()
        self.home=self.work/"state"
        self.root=self.work/"研究项目"
        self.tex=manuscript(self.root,content=r"""
\begin{figure}\includegraphics{chart.png}\caption{Observed curve}\label{fig:one}\end{figure}
\begin{table}\caption{Measurements}\end{table}
""")
        self.image=self.root/"chart.png"
        self.image.write_bytes(b"\x89PNG\r\n\x1a\nTest")
        self.pdf=self.root/"main.pdf"
        self.pdf.write_bytes(pdf(b"main paper"))
        self.secret=self.root/"notes.pdf"
        self.secret.write_bytes(pdf(b"unlisted"))
        (self.root/"private.md").write_text("not for publication")
        env=mock.patch.dict(os.environ,{"TEXVIEW_HOME":str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        self.catalog=tv.Library()

    def add(self,*flags):
        return self.catalog.register(tv.options(["add",*map(str,flags or (self.root,))]))

    def serve(self,*options):
        a=tv.App(tv.options(["library","--token","r",*options]))
        self.addCleanup(a.close)
        a.scan()
        b=Browser(a)
        b.login("r")
        return a,b

    def single(self,b):
        rows=b.get("/api/library")["items"]
        self.assertEqual(len(rows),1)
        return rows[0]

    def test_empty_no_disk_no_unrelated_projects_or_processes(self):
        with mock.patch.object(tv.subprocess,"Popen",side_effect=AssertionError):
            app,b=self.serve()
            self.assertEqual(app.args.bind,"127.0.0.1")
            self.assertEqual(b.get("/api/library")["items"],[])
            self.assertFalse(self.home.exists())
            self.assertFalse(b.get("/api/state")["caps"]["organize"])
            self.assertFalse(b.get("/api/state")["caps"]["source"])
            self.assertEqual(b.request("/api/library","POST",{"action":"archive","ids":[]})[0],403)
            self.assertFalse(self.home.exists())
            self.home.mkdir()
            (self.home/"config.toml").write_text('projects=["/never/shared"]\ntoken="old"\nadmin_token="old-admin"')
            a=tv.App(tv.options(["library"]))
            self.addCleanup(a.close)
            self.assertNotEqual(a.auth.token,"old")
            self.assertFalse(a.auth.admin)
            self.assertFalse(a.snapshot())

    def test_login_csrf_origin_authority_and_no_http_path_add(self):
        item=self.add()
        app,b=self.serve("--organize")
        c=Browser(app)
        for url in ("/","/api/state","/api/library","/api/download?p="+item["id"],"/api/bundle?ids="+item["id"]):
            self.assertEqual(c.request(url)[0],401,url)
        ticket=app.auth.ticket()
        code,headers,html=c.request("/?ticket="+ticket)
        self.assertEqual(code,200)
        self.assertIn(b"library.js",html)
        self.assertIn("HttpOnly",headers["Set-Cookie"])
        self.assertIn("SameSite=Strict",headers["Set-Cookie"])
        self.assertNotIn(ticket.encode(),html)
        self.assertIn("default-src 'none'",headers["Content-Security-Policy"])
        self.assertEqual(Browser(app).request("/?ticket="+ticket)[0],401)
        self.assertIn(b"/static/app.js",b.request(item["href"])[2])
        payload={"action":"archive","ids":[item["id"]]}
        self.assertEqual(c.request("/api/library","POST",payload)[0],403)
        for headers in ({"Origin":"http://other.test"},{"Sec-Fetch-Site":"cross-site"},{"X-Texview-CSRF":"invalid"}):
            self.assertEqual(b.request("/api/library","POST",payload,headers=headers)[0],403)
        unsafe={"ids":[item["id"]],"action":"add","path":str(self.work)}
        self.assertEqual(b.request("/api/library","POST",unsafe)[0],400)
        self.assertEqual(b.request("/api/library","POST",{**payload,"action":"remove"})[0],400)
        for url in ("/api/projects","/api/build","/api/latexdiff","/api/pair"):
            self.assertEqual(b.request(url,"POST",unsafe)[0],403)
        self.assertFalse(self.single(b)["archived"])

    def test_idempotent_project_flags_preserved_and_separate_papers(self):
        one=self.add(self.root,"--name","研究甲")
        ident=one["id"]
        self.assertTrue(one["created"])
        self.catalog.change({"action":"star","ids":[ident]})
        self.catalog.change({"action":"archive","ids":[ident]})
        again=self.add(self.tex)
        self.assertEqual(again["id"],ident)
        self.assertEqual(again["name"],"研究甲")
        self.assertFalse(again["created"])
        self.assertTrue(again["restored"])
        self.assertTrue(self.catalog.read()[ident]["starred"])
        extra=manuscript(self.root,"appendix.tex")
        with self.assertRaisesRegex(ValueError,"多份主稿"):
            self.add()
        other=self.add(extra)
        self.assertNotEqual(ident,other["id"])
        self.assertEqual(other["status"],"missing")
        pdfonly=self.add(self.root,"--pdf","notes.pdf")
        self.assertFalse(pdfonly["main"])
        self.assertEqual(pdfonly["pdf"],"notes.pdf")
        self.assertEqual(self.add(self.secret)["id"],pdfonly["id"])
        self.assertEqual(len(self.catalog.read()),3)
        self.assertEqual(stat.S_IMODE((self.home/"library.json").stat().st_mode),0o600)
        self.assertEqual(stat.S_IMODE(self.home.stat().st_mode),0o700)

    def test_live_registration_rename_archive_restore_and_revoke(self):
        app,b=self.serve("--organize")
        old=b.get("/api/state")["h"]
        item=self.add()
        ident=item["id"]
        self.assertNotEqual(b.get("/api/state")["h"],old)
        app.scan()
        row=self.single(b)
        self.assertEqual((row["status"],row["figures"],row["tables"]),("ready",1,1))
        request=lambda action,**extra:b.request("/api/library","POST",{"action":action,"ids":[ident],**extra})[0]
        self.assertEqual(request("rename",name="  修订版  "),200)
        self.assertEqual(request("rename",name="\n"),400)
        self.assertEqual(request("star"),200)
        self.assertEqual(request("archive"),200)
        self.assertTrue(self.single(b)["archived"])
        self.assertTrue(self.tex.exists())
        self.assertTrue(self.pdf.exists())
        self.assertFalse((self.root/".texview").exists())
        _,c=self.serve()
        new=self.single(c)
        self.assertTrue(new["starred"] and new["archived"])
        self.assertEqual(new["name"],"修订版")
        self.assertEqual(new["docId"],row["docId"])
        self.assertEqual(request("restore"),200)
        self.assertFalse(self.single(c)["archived"])
        self.catalog.change({"action":"remove","ids":[ident]},local=True)
        for url in ("/api/files?p="+ident,"/api/download?p="+ident,"/f/"+ident+"/main.pdf","/api/bundle?ids="+ident):
            self.assertEqual(c.request(url)[0],404,url)
        self.assertTrue(self.pdf.exists())
        self.assertEqual(b.get("/api/library")["items"],[])

    def test_concurrent_agents_no_lost_update_and_atomic_multi_change(self):
        docs=[]
        for n in range(8):
            file=self.root/f"extra-{n}.pdf"
            file.write_bytes(pdf(str(n).encode()))
            docs.append(file)
        with ThreadPoolExecutor(max_workers=6) as pool:
            results=list(pool.map(self.add,docs+docs))
        self.assertEqual(len(self.catalog.read()),8)
        self.assertEqual(sum(x["created"] for x in results),8)
        a,b=self.serve("--organize")
        ids=list(self.catalog.read())
        for invalid in ([],ids+["0"*20],ids+[ids[0]],[".."],[1],"anything"):
            self.assertIn(b.request("/api/library","POST",{"action":"archive","ids":invalid})[0],(400,404))
            self.assertFalse(any(row["archived"] for row in self.catalog.read().values()))
        self.assertEqual(b.request("/api/library","POST",{"action":"archive","ids":ids})[0],200)
        self.assertTrue(all(row["archived"] for row in self.catalog.read().values()))
        self.assertEqual(len(a.snapshot()),8)
        self.assertFalse(list(self.home.glob(".library-*")))

    def test_pin_pdf_no_related_source_or_other_file_access(self):
        with mock.patch("texview_core.files.walk",side_effect=AssertionError):
            item=self.add(self.pdf)
            a,b=self.serve()
        ident=item["id"]
        data=b.get("/api/files?p="+ident)
        self.assertEqual(data["sources"]+data["mains"]+data["docs"],[])
        self.assertEqual([p["path"] for p in data["pdfs"]],["main.pdf"])
        self.assertNotIn(str(self.work),json.dumps(b.get("/api/library"),ensure_ascii=False))
        for path in ["/f/"+ident+"/notes.pdf","/src/"+ident+"/main.tex","/f/"+ident+"/private.md",
                     "/api/log?p="+ident,"/api/commits?p="+ident,
                     "/f/"+ident+"/../notes.pdf","/f/"+ident+"/%2e%2e/notes.pdf","/api/figure?p="+ident+"&id=x"]:
            self.assertIn(b.request(path)[0],(403,404),path)
        self.assertFalse(a.args.track_pdf)
        self.assertFalse(a.args.build)

    def test_tabs_observe_only_their_selected_manuscript(self):
        first=self.add(self.tex)
        second=self.add(self.secret)
        a,b=self.serve()
        path="/api/state?p="+first["id"]
        state=b.get(path)
        self.assertEqual(state["projects"],[first["id"]])
        old=b.get("/api/state")["h"]
        self.secret.write_bytes(pdf(b"updated another paper"))
        a.scan()
        self.assertEqual(state,b.get(path))
        self.assertNotEqual(old,b.get("/api/state")["h"])
        self.assertEqual(b.get("/api/state?p="+second["id"])["projects"],[second["id"]])
        self.pdf.write_bytes(pdf(b"current paper"))
        a.scan()
        self.assertNotEqual(state,b.get(path))


    def test_ranges_filename_version_and_replacement(self):
        ident=self.add(self.root,"--name",'../A:*? "草稿"')["id"]
        a,b=self.serve()
        item=self.single(b)
        url="/api/download?"+urlencode({"p":ident,"v":item["v"]})
        status,h,body=b.request(url,headers={"Range":"bytes=0-6"})
        self.assertEqual((status,body),(206,self.pdf.read_bytes()[:7]))
        self.assertIn("attachment;",h["Content-Disposition"])
        self.assertIn("UTF-8''",h["Content-Disposition"])
        self.assertNotIn("/",h["Content-Disposition"])
        self.assertEqual(h["X-Content-Type-Options"],"nosniff")
        self.assertEqual(b.request(url,"HEAD")[2],b"")
        self.pdf.write_bytes(pdf(b"revision"))
        self.assertEqual(b.request(url)[0],412)
        self.assertEqual(b.request("/api/bundle?ids="+ident)[0],412)
        a.scan()
        self.assertEqual(b.request(url)[0],412)
        self.assertEqual(b.request("/api/bundle?ids="+ident+"&v="+item["v"])[0],412)
        self.assertEqual(b.request("/api/download?p="+ident)[2],self.pdf.read_bytes())
        self.pdf.write_bytes(b"%PDF-")
        a.scan()
        self.assertEqual(self.single(b)["status"],"pending")
        self.assertEqual(b.request("/api/download?p="+ident)[0],404)

    def test_zip_whitelist_duplicates_size_and_safety(self):
        x=self.add(self.tex,"--name","../CON")["id"]
        y=self.add(self.secret,"--name","../CON")["id"]
        a,b=self.serve()
        path="/api/bundle?ids="+x+","+y
        status,h,data=b.request(path)
        self.assertEqual(status,200)
        self.assertEqual(h["Content-Type"],"application/zip")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertFalse(z.testzip())
            names=z.namelist()
            self.assertEqual(len(names),len(set(names)))
            self.assertFalse(any(".." in n or n.startswith("/") or "\\" in n or n.endswith((".tex",".md",".docx")) for n in names))
            self.assertEqual(sorted(z.read(n) for n in names if n.endswith(".pdf")),
                             sorted([self.pdf.read_bytes(),self.secret.read_bytes()]))
            self.assertIn(self.image.read_bytes(),[z.read(n) for n in names])
            index=json.loads(z.read(next(n for n in names if n.endswith("captions.json"))))
            self.assertEqual([i["kind"] for i in index],["image","table"])
            self.assertTrue(any(n.endswith("图表目录.txt") for n in names))
        with zipfile.ZipFile(io.BytesIO(b.request(path+"&mode=pdf")[2])) as z:
            self.assertEqual(len(z.namelist()),2)
            self.assertTrue(all(n.endswith(".pdf") for n in z.namelist()))
        for url in (path+"&mode=source",path+"&v=stale",path+","+x,"/api/bundle?ids=../secret"):
            self.assertEqual(b.request(url)[0],400,url)
        with mock.patch("texview_core.downloads.ZIP_LIMIT",10):
            self.assertEqual(b.request(path)[0],413)
        with a.packing:
            self.assertEqual(b.request(path)[0],429)

    def test_escaped_files_and_reassigned_directory(self):
        outside=self.work/"elsewhere.pdf"
        outside.write_bytes(pdf(b"unauthorized"))
        bad=self.root/"bad.pdf"
        bad.symlink_to(outside)
        with self.assertRaises((ValueError,tv.Problem)):
            self.add(bad)
        with self.assertRaises((ValueError,tv.Problem)):
            self.add(self.root,"--pdf","../elsewhere.pdf")
        ident=self.add()["id"]
        a,b=self.serve()
        temp=self.work/"original"
        self.root.rename(temp)
        self.root.mkdir()
        self.pdf.write_bytes(outside.read_bytes())
        self.assertEqual(b.request("/api/download?p="+ident)[0],404)
        a.scan()
        self.assertEqual(self.single(b)["status"],"unavailable")
        self.root.rename(self.work/"renamed")
        temp.rename(self.root)
        a.scan()
        self.assertEqual(self.single(b)["status"],"ready")
        self.pdf.unlink()
        self.pdf.symlink_to(outside)
        self.assertEqual(b.request("/api/bundle?ids="+ident)[0],404)
        self.assertEqual(b.request("/api/download?p="+ident)[0],404)
        a.scan()
        self.assertEqual(self.single(b)["status"],"missing")
    def word(self,filename="稿件.docx",target="media/image19.png",external=False,doctype=False):
        doc=self.root/filename
        rels='<Relationships><Relationship Type="urn:test/image" Id="rId44" Target="'+target+'"'
        if external:
            rels+=' TargetMode="External"'
        rels+='/></Relationships>'
        xml="""<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
          xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><w:body>
          <w:p><w:r><w:t>private paragraph</w:t></w:r></w:p>
          <w:p><a:blip r:embed="rId44"/></w:p>
          <w:p><w:pPr><w:pStyle w:val="Caption"/></w:pPr><w:r><w:t>Figure 3. Curve</w:t></w:r></w:p>
          <w:p><w:pPr><w:pStyle w:val="Caption"/></w:pPr><w:r><w:t>Table 2. Counts</w:t></w:r></w:p>
          </w:body></w:document>"""
        if doctype:
            xml='<!DOCTYPE a [<!ENTITY a "test">]>'+xml
        with zipfile.ZipFile(doc,"w",compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("word/_rels/document.xml.rels",rels)
            z.writestr("word/document.xml",xml)
            z.writestr("word/media/image19.png",self.image.read_bytes())
            z.writestr("word/media/other.png",b"\x89PNG\r\n\x1a\nPRIVATE")
        return doc

    def test_docx_by_relationships_and_no_source_download(self):
        doc=self.word()
        output=doc.with_suffix(".pdf")
        output.write_bytes(pdf(b"export"))
        with mock.patch("texview_core.files.walk",side_effect=AssertionError):
            item=self.add(doc)
            a,b=self.serve()
        ident=item["id"]
        self.assertEqual((item["figures"],item["tables"]),(1,1))
        files=b.get("/api/files?p="+ident)
        self.assertFalse(files["sources"])
        self.assertEqual(len(files["pdfs"]),1)
        self.assertNotIn("word/media",json.dumps(files))
        self.assertNotIn("private paragraph",json.dumps(files))
        for uri in ("/src/","/f/"):
            self.assertEqual(b.request(uri+ident+"/paper.docx")[0],403)
        image,table=files["mains"][0]["figures"]
        self.assertEqual((image["kind"],image["label"],table["kind"]),("image","Figure 3","table"))
        url="/api/figure?"+urlencode({"p":ident,"id":image["id"],"m":doc.name,"v":image["v"]})
        status,h,data=b.request(url)
        self.assertEqual((status,h["Content-Type"],data),(200,"image/png",self.image.read_bytes()))
        zip_data=b.request("/api/bundle?ids="+ident)[2]
        with zipfile.ZipFile(io.BytesIO(zip_data)) as z:
            self.assertEqual(sum(n.endswith(".png") for n in z.namelist()),1)
            self.assertFalse(any(n.endswith((".docx",".xml")) for n in z.namelist()))
            self.assertNotIn(b"PRIVATE",zip_data)
        self.image.write_bytes(b"\x89PNG\r\n\x1a\nupdated")
        self.word()
        self.assertEqual(b.request(url)[0],412)
        a.scan()
        self.assertEqual(b.request(url)[0],412)
        self.assertNotEqual(b.get("/api/files?p="+ident)["mains"][0]["figures"][0]["v"],image["v"])

    def test_docx_rejects_external_media_paths_and_dtd(self):
        for n,settings in enumerate(({"target":"../../elsewhere.png"},{"external":True},{"doctype":True})):
            doc=self.word(f"{n}.docx",**settings)
            self.pdf.write_bytes(pdf(b"export"))
            item=self.add(self.root,"--docx",doc.name,"--pdf",self.pdf.name)
            self.assertEqual(item["status"],"ready")
            a,b=self.serve()
            files=b.get("/api/files?p="+item["id"])
            self.assertFalse(any(x["kind"]=="image" for x in files["mains"][0]["figures"]))
            if n==2:
                self.assertTrue(item["partial_figures"])

    def test_malformed_or_linked_library_fails_closed(self):
        x=self.add()
        a,b=self.serve("--organize")
        source=self.home/"library.json"
        original=source.read_bytes()
        source.write_text("broken")
        self.assertEqual(b.request("/api/library")[0],503)
        self.assertEqual(b.request("/api/download?p="+x["id"])[0],404)
        self.assertEqual(b.request("/api/library","POST",{"action":"star","ids":[x["id"]]})[0],503)
        self.assertEqual(source.read_text(),"broken")
        elsewhere=self.work/"elsewhere.json"
        elsewhere.write_bytes(original)
        source.unlink()
        source.symlink_to(elsewhere)
        self.assertEqual(b.request("/api/library")[0],503)
        with self.assertRaises(OSError):
            self.add()
        self.assertEqual(original,elsewhere.read_bytes())

    def test_cli_multiprocess_registration_and_reopen(self):
        files=[]
        for n in range(4):
            p=self.root/("chapter-"+str(n)+".pdf")
            p.write_bytes(pdf(str(n).encode()))
            files.append(p)
        def cli(*args):
            cmd=[sys.executable,"-B",str(tv.HERE/"texview.py"),*args,"--json"]
            return json.loads(subprocess.check_output(cmd,cwd=self.root,timeout=20))
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda p:cli("add",p),files))
        self.assertEqual({item["id"] for item in cli("projects")},{r["id"] for r in results})
        ids=[x["id"] for x in results]
        cli("star",ids[0])
        self.assertTrue(self.catalog.read()[ids[0]]["starred"])
        cli("unstar",ids[0])
        self.assertFalse(self.catalog.read()[ids[0]]["starred"])
        cli("archive",*ids)
        self.assertTrue(all(x["archived"] for x in cli("projects")))
        cli("restore",ids[0])
        cli("remove",ids[1])
        self.assertTrue(files[1].exists())
        self.assertEqual([x["id"] for x in cli("projects") if not x["archived"]],[ids[0]])

    def test_reject_unsafe_modes(self):
        for flags in (["--no-token"],["--build"],["--admin-token","secret"],["--allow-git"],["--track-pdf"],
                      ["--bind","0.0.0.0"],["--bind","192.168.1.50","--organize"],
                      ["--ssh-session","--detach"],["--ssh-session","--bind","192.168.1.50"],
                      ["--allow-projects-under",str(self.work)],[str(self.root)]):
            with self.subTest(flags=flags),self.assertRaises(SystemExit),contextlib.redirect_stderr(io.StringIO()):
                tv.options(["library",*flags])
        args=tv.options(["library","--bind","192.168.1.50"])
        self.assertTrue(args.token and not args.organize and args.pdf_only)
        args=tv.options(["library","--organize","--ssh-session"])
        self.assertEqual(args.bind,"127.0.0.1")
        self.assertFalse(args.detach)

    def test_windows_launcher_contains_no_specific_server_or_paper(self):
        data=library_launcher.render()
        self.assertEqual((library_launcher.ROOT/"client/texview-library.cmd").read_bytes(),data)
        self.assertIn(b"library --organize --ssh-session --port",data)
        self.assertIn(b"-L 127.0.0.1:",data)
        self.assertIn(b"X-Texview-Instance",data)
        self.assertNotIn(b"--token ",data)
        self.assertNotIn(b"-ExecutionPolicy",data)
        self.assertLess(max(map(len,data.splitlines())),8100)
        self.assertNotIn(b"\n",data.replace(b"\r\n",b""))
        self.assertIn(b"user@host",library_launcher.render("user@host"))
        for unsafe in ("user@host --port 3000","-F","abc;echo","bad%variable","$(cmd)","a'b"):
            with self.assertRaises(ValueError):
                library_launcher.render(unsafe)
