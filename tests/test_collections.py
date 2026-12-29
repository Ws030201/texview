"""Project aggregation, directory grants and their interaction with pinned papers."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock
from urllib.parse import urlencode
import zipfile

import texview as tv
from support import Browser, manuscript
from test_tracking import pdf


class Collections(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work=Path(tmp.name).resolve()
        self.root=self.work/"实验记录"
        self.home=self.work/"config"
        env=mock.patch.dict(os.environ,{"TEXVIEW_HOME":str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        self.library=tv.Library()
        self.main=manuscript(self.root,content=r"""
\begin{figure}\includegraphics{curve.png}\caption{Delta}\label{fig:curve}\end{figure}
\begin{table}\caption{Results}\end{table}
""")
        self.img=self.root/"curve.png"
        self.img.write_bytes(b"\x89PNG\r\n\x1a\nCurve")
        self.output=self.root/"main.pdf"
        self.output.write_bytes(pdf(b"paper"))
        self.notes=self.root/"notes.md"
        self.notes.write_text("# Methods\n<script>alert(1)</script>")
        self.sub=self.root/"results"
        self.sub.mkdir()
        self.data=self.sub/"results.csv"
        self.data.write_text('\ufeffname,count\n"item, A",12\n"<svg/onload=b>",13\n')
        self.appendix=self.sub/"Supplement.pdf"
        self.appendix.write_bytes(pdf(b"supplement"))

    def add(self,*args):
        return self.library.register(tv.options(["add",self.root.as_posix(),*args]))

    def start(self,*flags):
        app=tv.App(tv.options(["library","--token","reader",*flags]))
        self.addCleanup(app.close)
        app.scan()
        b=Browser(app)
        b.login("reader")
        return app,b

    @staticmethod
    def url(gid,asset):
        return "/api/project/file?"+urlencode({"project":gid,"id":asset["id"],"v":asset["v"]})

    def test_group_without_expanding_old_grants_and_readonly_home(self):
        doc=self.add("--main","main.tex","--name","The paper")
        gid=doc["project_id"]
        before=(self.home/"library.json").read_bytes()
        with mock.patch("texview_core.files.walk",side_effect=AssertionError):
            app,b=self.start()
            project,=b.get("/api/library")["projects"]
            self.assertEqual(project["id"],gid)
            self.assertFalse(project["directory"])
            self.assertEqual(project["href"],doc["project_href"])
            details=b.get("/api/project?id="+gid)
            self.assertEqual(details["assets"],[])
            self.assertEqual([f["kind"] for f in details["figures"]],["image","table"])
            self.assertFalse({"_word","source","line"}&details["figures"][0].keys())
            response=json.dumps(details,ensure_ascii=False)
            for name in (str(self.root),"Supplement.pdf","notes.md","results.csv","alert(1)"):
                self.assertNotIn(name,response)
            self.assertEqual(b.get("/api/files?p="+doc["id"])["groupId"],gid)
        self.assertEqual((self.home/"library.json").read_bytes(),before)
        payload={"scope":"project","action":"archive","ids":[gid]}
        self.assertEqual(b.request("/api/library","POST",payload)[0],403)
        self.assertEqual(b.request("/api/project?id="+doc["id"])[0],404)
        self.assertEqual(Browser(app).request("/api/project?id="+gid)[0],401)
        self.assertFalse((self.root/".texview").exists())

    def test_aggregate_across_nested_papers_and_atomic_project_actions(self):
        one=self.add("--main","main.tex","--name","Manuscript")
        gid=one["project_id"]
        two=self.add("--pdf","results/Supplement.pdf","--name","Supplement")
        self.assertEqual(two["project_id"],gid)
        other=self.work/"another"/self.root.name
        manuscript(other)
        alt=self.library.register(tv.options(["add",str(other)]))
        self.assertNotEqual(alt["project_id"],gid)
        app,b=self.start("--organize")
        self.assertEqual(len(b.get("/api/library")["projects"]),2)
        def view():
            return b.get("/api/project?id="+gid)["project"]
        def post(verb,**extra):
            return b.request("/api/library","POST",{"scope":"project","ids":[gid],"action":verb,**extra})[0]
        self.assertEqual(view()["ids"],[one["id"],two["id"]])
        self.assertEqual(view()["name"],self.root.name)
        self.assertEqual(post("rename",name="Observations"),200)
        self.assertEqual(view()["name"],"Observations")
        self.assertEqual(post("star"),200)
        self.assertEqual(post("archive",ids=[gid,"0"*20]),404)
        self.assertFalse(view()["archived"])
        for invalid in ({"scope":"directory"},{"directory":True},{"path":str(self.work)}):
            self.assertEqual(post("archive",**invalid),400)
        self.assertEqual(post("remove"),400)
        self.assertEqual(post("archive"),200)
        self.assertTrue(view()["archived"])
        self.assertTrue(all(self.library.read()[d["id"]]["archived"] for d in (one,two)))
        self.assertFalse(self.library.read()[alt["id"]]["archived"])
        self.assertEqual(post("restore"),200)
        self.assertEqual(self.add("--main","main.tex")["name"],"Manuscript")
        self.add("--project")
        app.scan()
        self.assertTrue(view()["starred"])
        self.assertEqual(view()["name"],"Observations")
        self.assertEqual(view()["documents"],2)
        self.assertEqual(view()["figures"],1)
        self.assertEqual(view()["tables"],1)
        self.assertEqual({d["name"] for d in b.get("/api/project?id="+gid)["items"]},
                         {"Manuscript","Supplement"})

    def test_parent_and_translation_auto_group_without_a_directory_grant(self):
        local=manuscript(self.sub,"manuscript/main.tex")
        (self.sub/"RiverStudy_zh.pdf").write_bytes(pdf(b"translation"))
        (self.root/"RiverStudy_en.pdf").write_bytes(pdf(b"original"))
        child=self.library.register(tv.options(["add",str(self.sub),"--main","manuscript/main.tex",
                                               "--pdf","RiverStudy_zh.pdf","--name","RiverStudy（译本）"]))
        parent=self.add("--main","main.tex","--pdf","RiverStudy_en.pdf","--name","Original text")
        before=(self.home/"library.json").read_bytes()
        with mock.patch("texview_core.files.walk",side_effect=AssertionError):
            app,b=self.start("--organize")
            group,=b.get("/api/library")["projects"]
            self.assertFalse(group["directory"])
            self.assertEqual(group["name"],"RiverStudy")
            self.assertEqual(group["id"],parent["project_id"])
            self.assertEqual(group["ids"],[parent["id"],child["id"]])
            data=b.get("/api/project?id="+group["id"])
            self.assertEqual(data["assets"],[])
            self.assertNotIn("Supplement.pdf",json.dumps(data))
            self.assertNotIn(str(self.root),json.dumps(data,ensure_ascii=False))
            self.assertEqual((self.home/"library.json").read_bytes(),before)
            for item in [child,parent]:
                self.assertEqual(b.get("/api/files?p="+item["id"])["groupId"],group["id"])
                self.assertEqual(b.request("/api/download?p="+item["id"])[0],200)
            response=b.request("/api/library","POST",{"ids":[group["id"]],"action":"rename",
                                                       "scope":"project","name":"A single study"})
            self.assertEqual(response[0],200)
            self.assertEqual(b.get("/api/library")["projects"][0]["name"],"A single study")
            self.assertEqual(self.library.read()[child["id"]]["name"],child["name"])
            self.assertTrue(local.exists())


    def test_parent_absorbs_pinned_descendants_preserving_reader_and_separate_grants(self):
        original=self.library.register(tv.options(["add",str(self.appendix),"--name","Child"]))
        grant=self.add("--project","--name","Entire project")
        gid=grant["project_id"]
        app,b=self.start("--organize")
        project,=b.get("/api/library")["projects"]
        self.assertEqual(project["id"],gid)
        self.assertEqual(project["name"],"Entire project")
        self.assertEqual(project["pdfs"],2)
        doc=next(d for d in b.get("/api/project?id="+gid)["items"] if d["id"]==original["id"])
        self.assertEqual(doc["prefix"],"results/")
        self.assertEqual(b.get("/api/files?p="+original["id"])["groupId"],gid)
        self.assertEqual(b.request("/f/"+original["id"]+"/Supplement.pdf")[2],self.appendix.read_bytes())
        again=self.library.register(tv.options(["add",str(self.appendix)]))
        self.assertEqual(again["project_id"],gid)
        self.assertEqual(again["href"],original["href"])
        child=self.library.register(tv.options(["add",str(self.sub),"--project","--name","Different project"]))
        app.scan()
        self.assertEqual(len(b.get("/api/library")["projects"]),2)
        parent=b.get("/api/project?id="+gid)
        self.assertEqual((parent["project"]["pdfs"],parent["project"]["data"]),(1,0))
        sub=b.get("/api/project?id="+child["project_id"])
        self.assertEqual((sub["project"]["pdfs"],sub["project"]["data"]),(1,1))
        self.assertEqual(sub["items"][0]["id"],original["id"])
        self.assertEqual(sub["items"][0]["prefix"],"")
        self.assertEqual(sub["project"]["name"],"Different project")
        self.assertEqual(b.request("/api/library","POST",{"action":"archive","ids":[gid],"scope":"project"})[0],200)
        self.assertFalse(self.library.read()[original["id"]]["archived"])


    def test_directory_live_files_ranges_assets_and_revoke(self):
        grant=self.add("--project","--name","Research")
        gid=grant["project_id"]
        self.assertEqual(grant["id"],self.add("--project")["id"])
        app,b=self.start()
        view=lambda:b.get("/api/project?id="+gid)
        detail=view()
        project=detail["project"]
        self.assertEqual([project[k] for k in ("name","pdfs","figures","notes","data")],
                         ["Research",2,1,1,1])
        self.assertFalse(project["partial"])
        files={f["kind"]:f for f in detail["assets"]}
        image=self.url(gid,files["image"])
        self.assertEqual(b.request(image,headers={"Range":"bytes=0-3"})[2],self.img.read_bytes()[:4])
        self.assertEqual(b.get(self.url(gid,files["markdown"]))["text"],self.notes.read_text())
        self.assertEqual(b.get(self.url(gid,files["csv"]))["rows"][1],["item, A","12"])
        self.assertEqual(Browser(app).request(image)[0],401)
        doc=next(d for d in detail["items"] if d["pdf"]=="results/Supplement.pdf")
        url="/f/"+doc["id"]+"/results/Supplement.pdf"
        self.assertEqual(b.request(url,headers={"Range":"bytes=0-7"})[2],self.appendix.read_bytes()[:8])
        self.assertEqual(b.request("/f/"+doc["id"]+"/main.pdf")[0],404)
        self.assertEqual(b.get("/api/files?p="+doc["id"])["groupId"],gid)
        self.assertEqual(b.request("/src/"+doc["id"]+"/notes.md")[0],403)
        first=detail["h"]
        with mock.patch("texview_core.files.walk",side_effect=AssertionError):
            app.scan()
            self.assertEqual(view()["h"],first)
        self.img.write_bytes(b"\x89PNG\r\n\x1a\nNew")
        self.assertEqual(b.request(image)[0],412)
        self.appendix.write_bytes(b"%PDF-")
        app.scan()
        self.assertEqual(next(d for d in view()["items"] if d["id"]==doc["id"])["status"],"pending")
        self.assertTrue(b.get("/api/files?p="+doc["id"])["pendingPdf"])
        self.assertEqual(b.request(url)[0],404)
        self.appendix.write_bytes(pdf(b"new revision"))
        new=self.sub/"new.md"
        new.write_text("new")
        app.scan()
        self.assertNotEqual(view()["h"],first)
        self.assertEqual(view()["project"]["notes"],2)
        self.assertEqual(b.request(url)[2],self.appendix.read_bytes())
        self.assertEqual(b.request(image)[0],412)
        new.unlink()
        app.scan()
        self.assertEqual(view()["project"]["notes"],1)
        self.library.change({"action":"remove","ids":[grant["id"]]},local=True)
        for target in (url,image,"/api/project?id="+gid,"/api/download?p="+doc["id"]):
            self.assertEqual(b.request(target)[0],404)
        self.assertEqual(b.get("/api/library")["projects"],[])
        self.assertTrue(self.output.exists())

    def test_skips_sensitive_names_caches_links_and_malformed_files(self):
        outside=self.work/"outside.md"
        outside.write_text("outside")
        (self.root/"link.md").symlink_to(outside)
        (self.root/"internal.md").symlink_to(self.notes)
        (self.root/"hard.md").hardlink_to(outside)
        (self.root/"folder").symlink_to(self.sub,target_is_directory=True)
        for rel in (".hidden.md","private/read.md","API_KEY.csv","密钥.md","cache/diagram.csv",
                    "__pycache__/abc.md",".git/config.md","other/secret.csv","token.md","x.log",
                    "x.tex","x.txt","wrong.jpg","pending.pdf","object.svg","bad.csv"):
            path=self.root/rel
            path.parent.mkdir(exist_ok=True,parents=True)
            path.write_bytes(b"\0" if rel=="bad.csv" else b"never exposed")
        gid=self.add("--project")["project_id"]
        app,b=self.start()
        detail=b.get("/api/project?id="+gid)
        self.assertEqual({a["path"] for a in detail["assets"]},{"curve.png","notes.md","results/results.csv"})
        self.assertEqual(len(detail["items"]),2)
        asset=next(a for a in detail["assets"] if a["path"]=="notes.md")
        url=self.url(gid,asset)
        for bad in ("../outside.md","results/results.csv","%2E%2E%2Foutside.md",".git/config.md"):
            self.assertEqual(b.request(url.replace(asset["id"],bad))[0],404)
        self.notes.unlink()
        self.notes.symlink_to(outside)
        self.assertEqual(b.request(url)[0],404)
        self.root.rename(self.work/"old")
        self.root.mkdir()
        self.notes.write_text("replacement")
        self.assertEqual(b.request(url)[0],404)
        app.scan()
        detail=b.get("/api/project?id="+gid)
        self.assertFalse(detail["project"]["available"])
        self.assertFalse(detail["items"] or detail["assets"])

    def test_project_zip_includes_ready_papers_and_figures_only(self):
        doc=self.add("--main","main.tex")
        gid=doc["project_id"]
        self.add("--project")
        manuscript(self.root,"waiting.tex")
        self.add("--main","waiting.tex")
        second=self.root/"free.png"
        second.write_bytes(b"\x89PNG\r\n\x1a\nOther")
        app,b=self.start()
        url="/api/bundle?projects="+gid
        for mode,n in (("figures",2),("pdf",0)):
            code,_,data=b.request(url+"&mode="+mode)
            self.assertEqual(code,200)
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                self.assertEqual(sum(name.endswith(".pdf") for name in z.namelist()),2)
                self.assertEqual(sum(name.endswith(".png") for name in z.namelist()),n)
                self.assertFalse(any(name.endswith((".md",".csv",".tex")) for name in z.namelist()))
        self.assertEqual(b.request(url+"&ids="+doc["id"])[0],400)
        self.assertEqual(b.request(url.replace(gid,"c"*20))[0],404)
        self.assertEqual(b.request(url+"&mode=source")[0],400)
        self.assertEqual(b.request(url+","+gid)[0],400)

    def test_bundle_plan_matches_zip_and_uses_explicit_order(self):
        doc=self.add("--main","main.tex","--name","Paper")
        gid=doc["project_id"]
        self.add("--project")
        app,b=self.start()
        items=b.get("/api/project?id="+gid)["items"]
        other=next(i for i in items if i["id"]!=doc["id"])
        url="/api/bundle/plan?projects="+gid
        self.assertEqual(Browser(app).request(url)[0],401)
        self.assertEqual(b.request(url+"&ids="+doc["id"])[0],400)
        self.assertEqual(b.request(url.replace(gid,"../secret"))[0],400)
        for query,n in (("projects="+gid,2),("ids="+other["id"],1),
                        ("ids="+other["id"]+","+doc["id"],2)):
            plan=b.get("/api/bundle/plan?"+query)
            self.assertEqual(len(plan["papers"]),n)
            if query.startswith("ids="):
                self.assertEqual(plan["papers"][0]["id"],other["id"])
            self.assertNotIn(str(self.root),json.dumps(plan,ensure_ascii=False))
            files=plan["files"]
            self.assertFalse(any(f["path"].endswith((".csv",".tex",".md")) for f in files))
            self.assertEqual(sum(f["kind"]=="paper" for f in files),n)
            self.assertEqual(sum(f["kind"]=="index" for f in files),2 if n==2 else 0)
            target="/api/bundle?"+query+"&expected="
            self.assertEqual(b.request(target+"changed")[0],412)
            code,_,body=b.request(target+plan["digest"])
            self.assertEqual(code,200)
            with zipfile.ZipFile(io.BytesIO(body)) as archive:
                self.assertEqual([f["path"] for f in files],archive.namelist())
                self.assertEqual([f["size"] for f in files],[i.file_size for i in archive.infolist()])
                self.assertEqual(sum(i.file_size for i in archive.infolist()),plan["size"])
        self.assertFalse((self.root/".texview").exists())

    def test_bundle_rechecks_changed_assets_and_scope(self):
        doc=self.add("--main","main.tex","--name","Paper")
        self.add("--project")
        app,b=self.start()
        query="?projects="+doc["project_id"]
        def planned():
            return "/api/bundle"+query+"&expected="+b.get("/api/bundle/plan"+query)["digest"]
        target=planned()
        self.img.write_bytes(b"\x89PNG\r\n\x1a\nUpdated")
        self.assertEqual(b.request(target)[0],412)
        app.scan()
        self.assertEqual(b.request(target)[0],412)
        next_target=planned()
        (self.root/"another.pdf").write_bytes(pdf(b"new"))
        app.scan()
        self.assertEqual(b.request(next_target)[0],412)
        self.assertEqual(b.request(planned())[0],200)

    def test_bundle_rechecks_access_before_sending_archive(self):
        grant = self.add("--main", "main.tex")
        keep = self.add("--pdf", "results/Supplement.pdf")
        _, browser = self.start()
        url = "/api/bundle?ids=" + grant["id"] + "," + keep["id"] + "&mode=pdf"

        reads = 0

        def remove_during_read(*args, **kwargs):
            nonlocal reads
            reads += 1
            if reads == 2:
                self.library.change({"action": "remove", "ids": [grant["id"]]}, local=True)
            return tv.open_figure(*args, **kwargs)

        with mock.patch("texview_core.downloads.open_figure", side_effect=remove_during_read):
            code, _, body = browser.request(url)
        self.assertEqual(reads, 2)
        self.assertIn(code, (404, 412))
        self.assertFalse(zipfile.is_zipfile(io.BytesIO(body)))
        remaining, = browser.get("/api/library")["items"]
        self.assertEqual(remaining["id"], keep["id"])

    def test_bundle_rechecks_directory_grant_for_loose_images(self):
        self.output.unlink()
        self.appendix.unlink()
        grant = self.add("--project")
        _, browser = self.start()

        def remove_directory(*args, **kwargs):
            self.library.change({"action": "remove", "ids": [grant["id"]]}, local=True)
            return tv.open_figure(*args, **kwargs)

        with mock.patch("texview_core.downloads.open_figure", side_effect=remove_directory):
            code, _, body = browser.request("/api/bundle?projects=" + grant["project_id"])
        self.assertIn(code, (404, 412))
        self.assertFalse(zipfile.is_zipfile(io.BytesIO(body)))
        self.assertEqual(browser.get("/api/library")["projects"], [])

    def test_bundle_ignores_unrelated_removal(self):
        paper = self.add("--main", "main.tex")
        other = self.work / "unselected"
        manuscript(other)
        unused = self.library.register(tv.options(["add", str(other)]))
        app, browser = self.start()

        def remove_other(*args, **kwargs):
            self.library.change({"action": "remove", "ids": [unused["id"]]}, local=True)
            return tv.open_figure(*args, **kwargs)

        with mock.patch("texview_core.downloads.open_figure", side_effect=remove_other):
            code, _, body = browser.request("/api/bundle?ids=" + paper["id"] + "&mode=pdf")
        self.assertEqual(code, 200)
        self.assertNotIn(unused["id"], app.shelf.grants)
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            name, = archive.namelist()
            self.assertEqual(archive.read(name), self.output.read_bytes())

    def test_combined_directory_and_paper_are_one_atomic_grant(self):
        with self.assertRaises(ValueError):
            self.add("--project","--main","typo.tex")
        self.assertFalse(self.library.read())
        paper=self.add("--main","main.tex","--name","Paper title")
        both=self.add("--project","--name","Research area","--main","main.tex","--pdf","main.pdf")
        self.assertEqual(both["paper_id"],paper["id"])
        self.assertEqual(both["paper_href"],paper["href"])
        self.assertEqual(both["href"],paper["project_href"])
        self.assertEqual(both["figures"],1)
        again=self.add("--project","--main","main.tex")
        self.assertFalse(again["created"])
        self.assertEqual(again["id"],both["id"])
        self.assertEqual(len(self.library.read()),2)
        app,b=self.start()
        view=b.get("/api/project?id="+both["project_id"])
        self.assertEqual(view["project"]["name"],"Research area")
        self.assertEqual(view["project"]["documents"],2)
        self.assertEqual(view["items"][0]["name"],"Paper title")
        self.assertEqual(len(view["figures"]),2)
        self.library.change({"action":"remove","ids":[both["id"]]},local=True)
        result=b.get("/api/project?id="+both["project_id"])
        self.assertEqual(result["project"]["documents"],1)
        self.assertEqual(result["assets"],[])
        self.assertFalse(result["project"]["directory"])
        self.assertEqual(b.request(paper["href"])[0],200)


    def test_slow_directory_scan_does_not_block_or_restore_a_revoked_grant(self):
        grant=self.add("--project")
        app,b=self.start()
        path="/api/project?id="+grant["project_id"]
        event,release=threading.Event(),threading.Event()
        (self.sub/"extra.md").write_text("new")
        walk=tv.walk
        def slow(*args,**kwargs):
            event.set()
            if not release.wait(5):
                raise TimeoutError("HTTP reader waited for background directory traversal")
            yield from walk(*args,**kwargs)
        with mock.patch("texview_core.files.walk",slow):
            task=threading.Thread(target=app.scan)
            task.start()
            try:
                self.assertTrue(event.wait(3))
                self.assertEqual(b.get(path)["project"]["notes"],1)
                self.library.change({"action":"remove","ids":[grant["id"]]},local=True)
                self.assertEqual(b.request(path)[0],404)
                self.assertTrue(task.is_alive())
            finally:
                release.set()
                task.join(5)
        self.assertFalse(task.is_alive())
        self.assertEqual(b.request(path)[0],404)
        self.assertFalse(b.get("/api/library")["projects"])

    def test_image_only_project_zip_does_not_include_notes(self):
        self.output.unlink()
        self.appendix.unlink()
        gid=self.add("--project")["project_id"]
        app,b=self.start()
        view=b.get("/api/project?id="+gid)
        self.assertEqual(view["items"],[])
        self.assertEqual(view["project"]["figures"],1)
        url="/api/bundle?projects="+gid
        self.assertEqual(b.request(url+"&mode=pdf")[0],409)
        code,_,body=b.request(url+"&mode=figures")
        self.assertEqual(code,200)
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            name,=archive.namelist()
            self.assertTrue(name.endswith(".png"))
            self.assertEqual(archive.read(name),self.img.read_bytes())


    def test_limits_and_empty_directory(self):
        empty=self.work/"empty"
        empty.mkdir()
        grant=self.library.register(tv.options(["add",str(empty),"--project"]))
        gid=self.add("--project")["project_id"]
        self.data.write_text("header,count\n"+"a,1\n"*250)
        self.notes.write_text("W"*(tv.PROJECT_TEXT_BYTES+50))
        app,b=self.start()
        none=b.get("/api/project?id="+grant["project_id"])
        self.assertFalse(none["items"] or none["assets"])
        for f in b.get("/api/project?id="+gid)["assets"]:
            if f["kind"] in ("csv","markdown"):
                self.assertTrue(b.get(self.url(gid,f))["partial"])
        with mock.patch("texview_core.assets.PROJECT_FILE_LIMIT",2):
            (self.root/"new-file.md").write_text("test")
            app.scan()
            self.assertTrue(b.get("/api/project?id="+gid)["project"]["partial"])
        with self.assertRaises(ValueError):
            self.library.register(tv.options(["add",str(self.main),"--project"]))
        for flags in (["remove","a"*20,"--project"],["library","--project"],
                      ["add",str(self.root),"--project","--pdf","main.pdf"]):
            with self.assertRaises(SystemExit),contextlib.redirect_stderr(io.StringIO()):
                tv.options(flags)
