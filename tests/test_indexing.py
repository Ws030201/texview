"""Exercise change detection without timing assertions or real project data."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import Browser, manuscript
from test_tracking import pdf
from texview_core import files
from texview_core.catalog import LIBRARY_FILE

import texview as tv


class PollingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.root = self.work / "project"
        self.main = manuscript(self.root)
        self.home = self.work / "config"
        self.enterContext(mock.patch.dict(os.environ, {"TEXVIEW_HOME": str(self.home)}))

    def test_idle_uses_one_pinned_directory_per_parent_and_no_reparse(self):
        for folder in ("methods", "discussion"):
            path = self.root / folder
            path.mkdir()
            for i in range(50):
                (path / f"{i}.md").write_text("Notes")
        index = tv.Index(self.root)
        index.update()
        data = index.data
        self.assertEqual(len(data["docs"]), 100)
        with (
            mock.patch.object(files, "directory_fd", wraps=files.directory_fd) as pin,
            mock.patch.object(files, "safe", side_effect=AssertionError("per-file resolution")),
            mock.patch.object(files, "walk", side_effect=AssertionError("full rescan")),
        ):
            index.update()
        self.assertIs(data, index.data)
        self.assertEqual(pin.call_count, 3)

    def test_pdf_replaced_with_same_size_and_mtime_is_detected(self):
        path = self.root / "main.pdf"
        path.write_bytes(pdf(b"one"))
        index = tv.Index(self.root, paper=tv.Paper("main.tex", "main.pdf"))
        index.update()
        before = index.data["pdfs"][0]
        replacement = self.work / "updated.pdf"
        replacement.write_bytes(pdf(b"two"))
        os.utime(replacement, ns=(before["ns"], before["ns"]))
        replacement.replace(path)
        index.update()
        after = index.data["pdfs"][0]
        self.assertEqual((after["ns"], after["size"]), (before["ns"], before["size"]))
        self.assertNotEqual(before["v"], after["v"])
        path.unlink()
        index.update()
        self.assertFalse(index.data["pdfs"])

    def test_full_scan_recovers_after_root_goes_offline(self):
        index = tv.Index(self.root)
        index.update()
        self.assertEqual(len(index.data["mains"]), 1)
        offline = self.work / "offline"
        self.root.rename(offline)
        index.update()
        self.assertFalse(index.data["mains"])
        offline.rename(self.root)
        index.update()
        self.assertEqual([m["path"] for m in index.data["mains"]], ["main.tex"])
        self.assertFalse(index.stale())

    def test_missing_figure_folder_is_polled_once(self):
        body = "\n".join(r"\includegraphics{plots/p%d.png}" % i for i in range(100))
        manuscript(self.root, content=body)
        index = tv.Index(self.root, paper=tv.Paper("main.tex", "main.pdf"))
        index.update()
        self.assertEqual(len(index.data["mains"][0]["figures"]), 100)
        with (
            mock.patch.object(files, "directory_fd", wraps=files.directory_fd) as pin,
            mock.patch.object(files, "file_info", side_effect=AssertionError("repeated lookups")),
        ):
            self.assertFalse(index.stale())
        self.assertEqual(pin.call_count, 2)

    def test_literal_dependency_and_missing_output_directory_can_appear(self):
        manuscript(self.root, content=r"\includegraphics{charts/curve}")
        index = tv.Index(self.root, paper=tv.Paper("main.tex", "out/report.pdf"))
        index.update()
        self.assertEqual(index.data["mains"][0]["figures"][0]["kind"], "missing")
        self.assertFalse(index.stale())
        (self.root / "out").mkdir()
        (self.root / "charts").mkdir()
        (self.root / "out/report.pdf").write_bytes(pdf(b"first"))
        (self.root / "charts/curve.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        index.update()
        self.assertEqual(index.data["mains"][0]["figures"][0]["kind"], "image")
        self.assertEqual(index.data["pdfs"][0]["path"], "out/report.pdf")
        self.assertFalse(index.stale())

    def test_parent_link_must_stay_inside_root_and_track_target_edits(self):
        local = self.root / "real"
        local.mkdir()
        target = local / "file.pdf"
        target.write_bytes(pdf(b"first"))
        link = self.root / "out"
        link.symlink_to(local, target_is_directory=True)
        index = tv.Index(self.root, paper=tv.Paper("", "out/file.pdf"))
        index.update()
        before = index.data["pdfs"][0]
        self.assertFalse(index.stale())
        target.write_bytes(pdf(b"revised"))
        index.update()
        self.assertNotEqual(before["v"], index.data["pdfs"][0]["v"])
        other = self.work / "other"
        other.mkdir()
        (other / "file.pdf").write_bytes(pdf(b"private"))
        link.unlink()
        link.symlink_to(other, target_is_directory=True)
        index.update()
        self.assertFalse(index.data["pdfs"])
        self.assertFalse(index.stale())
        with self.assertRaises(tv.Problem):
            tv.open_local(self.root, "out/file.pdf")

    def test_file_link_in_a_full_walk_does_not_bypass_path_policy(self):
        path = self.root / "copy.tex"
        path.symlink_to(self.main)
        (self.root / "wrong.pdf").symlink_to(self.main)
        (self.root / "invalid\\name.tex").write_text(self.main.read_text())
        index = tv.Index(self.root)
        index.update()
        self.assertEqual({s["path"] for s in index.data["mains"]}, {"main.tex", "copy.tex"})
        self.assertFalse(index.data["pdfs"])
        self.assertFalse(index.stale())
        self.main.write_text("Body only")
        index.update()
        self.assertFalse(index.data["mains"])

    def start_library(self, *flags):
        (self.root / "main.pdf").write_bytes(pdf(b"first"))
        grant = tv.Library().register(tv.options(["add", str(self.root), "--project", *flags]))
        app = tv.App(tv.options(["library", "--token", "test"]))
        self.addCleanup(app.close)
        app.scan()
        client = Browser(app)
        client.login("test")
        return app, client, grant

    def test_unchanged_grants_skip_disk_parse_and_grouping(self):
        app, client, grant = self.start_library("--main", "main.tex")
        generation = app.state_hash()
        with (
            mock.patch.object(app.library, "read", side_effect=AssertionError("catalog read")),
            mock.patch("texview_core.shelf.grouped_catalog", side_effect=AssertionError("regroup")),
            mock.patch.object(files, "walk", side_effect=AssertionError("full rescan")),
        ):
            app.scan()
            view = client.get("/api/library")
        self.assertEqual(view["h"], generation)
        self.assertEqual(view["projects"][0]["id"], grant["project_id"])
        self.assertEqual(len(view["items"]), 1)

    def test_summary_is_authenticated_and_bounded_and_skips_tool_probes(self):
        for i in range(50):
            (self.root / f"{i}.pdf").write_bytes(pdf(str(i).encode()))
        app, client, _ = self.start_library()
        url = "/api/state?summary=1"
        self.assertEqual(Browser(app).request(url)[0], 401)
        full = client.get("/api/state")
        self.assertEqual(len(full["projects"]), 51)
        with mock.patch("shutil.which", side_effect=AssertionError("unused tool probe")):
            response = client.get(url)
            self.assertEqual(client.request("/static/reader.js")[0], 200)
        self.assertEqual(response, {k: full[k] for k in ("h", "csrf")})
        self.assertLess(len(response["h"]), 64)
        self.assertEqual(response["h"], client.get("/api/library")["h"])

    def test_unrelated_folder_updates_do_not_interrupt_a_reader(self):
        app, client, _ = self.start_library()
        ident = client.get("/api/library")["items"][0]["id"]
        url = "/api/state?p=" + ident
        initial = client.get(url)
        old = client.get("/api/state?summary=1")
        other = self.root / "other.pdf"
        other.write_bytes(pdf(b"another paper"))
        app.scan()
        self.assertNotEqual(old, client.get("/api/state?summary=1"))
        self.assertEqual(initial, client.get(url))
        (self.root / "main.pdf").write_bytes(pdf(b"revised"))
        app.scan()
        current = client.get(url)
        self.assertNotEqual(initial, current)
        self.assertEqual(current["projects"], [ident])
        (self.root / "main.pdf").unlink()
        app.scan()
        self.assertEqual(client.get(url)["projects"], [])

    def test_only_tex_changes_which_images_belong_to_a_paper(self):
        for rel in ("first.png", "second.png"):
            (self.root / rel).write_bytes(b"\x89PNG\r\n\x1a\n")
        manuscript(self.root, content=r"\includegraphics{first.png}")
        app, client, grant = self.start_library("--main", "main.tex")
        url = "/api/project?id=" + grant["project_id"]
        old = client.get(url)
        self.assertEqual([x["path"] for x in old["assets"]], ["second.png"])
        manuscript(self.root, content=r"\includegraphics{second.png}")
        with mock.patch.object(app.library, "read", side_effect=AssertionError("catalog read")):
            app.scan()
        new = client.get(url)
        self.assertNotEqual(old["h"], new["h"])
        self.assertEqual([x["path"] for x in new["assets"]], ["first.png"])
        self.assertEqual([x["path"] for x in new["figures"]], ["second.png"])

    def test_cached_grants_stop_on_permission_or_manifest_errors_and_recover(self):
        app, client, grant = self.start_library()
        path = self.home / LIBRARY_FILE
        data = path.read_bytes()
        doc = client.get("/api/library")["items"][0]["id"]
        for item, mode in ((self.home, 0o777), (path, 0o644)):
            with self.subTest(item=item):
                permissions = item.stat().st_mode & 0o777
                item.chmod(mode)
                self.assertEqual(client.request("/api/library")[0], 503)
                self.assertEqual(client.request("/api/download?p=" + doc)[0], 404)
                item.chmod(permissions)
                app.scan()
                self.assertEqual(
                    client.get("/api/library")["projects"][0]["id"], grant["project_id"]
                )
        path.write_bytes(b"{")
        self.assertEqual(client.request("/api/library")[0], 503)
        self.assertFalse(app.snapshot())
        path.write_bytes(data)
        app.scan()
        self.assertEqual(client.request("/api/download?p=" + doc)[0], 200)

    def test_directory_replaced_and_restored_without_catalog_writes(self):
        app, client, grant = self.start_library()
        original = self.work / "original"
        self.root.rename(original)
        self.root.mkdir()
        (self.root / "other.pdf").write_bytes(pdf(b"not published"))
        app.scan()
        self.assertFalse(client.get("/api/library")["projects"][0]["available"])
        self.assertFalse(app.snapshot())
        self.root.rename(self.work / "replacement")
        original.rename(self.root)
        app.scan()
        view = client.get("/api/project?id=" + grant["project_id"])
        self.assertEqual([x["file"] for x in view["items"]], ["main.pdf"])


if __name__ == "__main__":
    unittest.main()
