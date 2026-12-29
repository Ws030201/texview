"""Exercise the installer against a disposable, never live, skill directory."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tools import install
from scripts.texview_core import installation


class Installation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.target = self.root / "skills" / "texview"
        self.target.mkdir(parents=True)
        sink = contextlib.redirect_stdout(io.StringIO())
        sink.__enter__()
        self.addCleanup(sink.__exit__, None, None, None)

    def original(self):
        (self.target/"SKILL.md").write_text("original")
        (self.target/"scripts").mkdir()
        (self.target/"scripts"/"texview.py").write_text("# old")
        (self.target/"keep").write_text("previous settings")

    def test_preview_backup_and_installed_example(self):
        self.original()
        install.install(self.target, False)
        self.assertEqual(len(list(self.target.parent.iterdir())), 1)
        self.assertEqual((self.target/"SKILL.md").read_text(), "original")
        install.install(self.target, True)
        backup, = self.target.parent.glob(".texview.backup-*")
        self.assertEqual((backup/"keep").read_text(), "previous settings")
        self.assertEqual((backup/"SKILL.md").read_text(), "original")
        self.assertFalse((self.target/"keep").exists())
        install.verify(self.target)
        self.assertTrue((self.target/"docs/versions.png").is_file())
        proc = subprocess.run([sys.executable, "-B", "texview.py", "list", "--json",
                               "examples/minimal", "examples/chinese"], check=True, capture_output=True,
                              cwd=self.target, env={**os.environ, "TEXVIEW_HOME": str(self.root/"test-home")})
        for group in ("minimal", "chinese"):
            self.assertEqual(json.loads(proc.stdout)[group][0]["path"], "main.tex")

    def test_portable_skill_only(self):
        self.original()
        install.install(self.target,True,skill_only=True)
        self.assertEqual({p.name for p in self.target.iterdir()},{"SKILL.md","scripts","agents","references"})
        self.assertTrue((self.target/"agents/openai.yaml").is_file())
        for name in ("figures.js","reading.js","reading.css","paper-layout.js","feedback.js","records.js",
                     "annotations.js","annotations.css","figure-notes.js","marks.js","language.js"):
            path=Path("scripts/static")/name
            self.assertEqual((self.target/path).read_bytes(),(install.SOURCE/path).read_bytes())
        install.verify(self.target)
        env={**os.environ,"TEXVIEW_HOME":str(self.root/"home")}
        project=self.root/"project"
        project.mkdir()
        (project/"mine.tex").write_text(r"\documentclass{article}")
        result=subprocess.check_output([sys.executable,"-B",str(self.target/"scripts/texview.py"),
                                        "list",".","--json"],env=env,cwd=project)
        self.assertEqual(json.loads(result)["project"][0]["path"],"mine.tex")
        self.assertEqual([p.name for p in project.iterdir()],["mine.tex"])

    def test_text_skill_is_independent_and_cannot_overwrite_viewer(self):
        other=self.target.parent/"texview-paper-check"
        install.install(other,False,paper_check=True)
        self.assertFalse(other.exists())
        install.install(other,True,paper_check=True)
        self.assertTrue((other/"references/cases.md").is_file())
        self.assertFalse((other/"scripts/static").exists())
        self.assertTrue(all(p.suffix in (".py",".md",".yaml") or p==other/"examples/trial.tex"
                            for p in other.rglob("*") if p.is_file()))
        install.install(other,True,paper_check=True)
        install.install(self.target.parent/"viewer",True,skill_only=True)
        with self.assertRaises(ValueError):
            install.install(self.target.parent/"viewer",True,paper_check=True)
        with self.assertRaises(ValueError):
            install.install(other,True,skill_only=True)

    def test_failed_switch_restores_original(self):
        self.original()
        rename = Path.rename
        def guarded_rename(source, dest):
            if source != self.target and source.parent.name.startswith(".texview-install-"):
                raise OSError("simulated rename failure")
            return rename(source, dest)
        with mock.patch.object(Path, "rename", guarded_rename), self.assertRaises(OSError):
            install.install(self.target, True)
        self.assertEqual((self.target/"keep").read_text(), "previous settings")
        self.assertEqual(len(list(self.target.parent.iterdir())), 1)

    def test_unsafe_targets_rejected(self):
        link = self.root/"alias"
        link.symlink_to(install.SOURCE, target_is_directory=True)
        for path in (link, link/"nested", self.target):
            with self.subTest(path=path), self.assertRaises(ValueError):
                install.install(path, False)

    def test_runtime_inventory_covers_each_server_module_and_web_asset(self):
        for folder, names, extensions in (
            ("texview_core", installation.CORE_FILES, {".py"}),
            ("static", installation.WEB_FILES, {".html", ".js", ".mjs", ".css", ".svg"}),
        ):
            root = install.SOURCE / "scripts" / folder
            actual = [p.name for p in root.iterdir() if p.is_file() and p.suffix in extensions]
            self.assertCountEqual(names, actual, folder)

    def test_partial_skill_is_diagnosable_and_check_still_works_without_the_server(self):
        self.original()
        install.install(self.target, True, skill_only=True)
        scripts = self.target / "scripts"
        project = self.root / "example"
        project.mkdir()
        (project / "main.tex").write_text(r"\documentclass{article}")
        (project / "texview_core.py").write_text("raise AssertionError('must not import project code')")
        env = {**os.environ, "TEXVIEW_HOME": str(self.root / "state")}

        def run(*args):
            return subprocess.run(
                [sys.executable, "-I", "-S", str(scripts / "texview.py"), *args],
                env=env, cwd=project, capture_output=True, timeout=10,
            )

        self.assertEqual(run("list", ".", "--json").returncode, 0)
        self.assertFalse(list(scripts.rglob("__pycache__")))
        missing = scripts / "texview_core/word.py"
        missing.rename(self.root / "missing.py")
        link = scripts / "static/shelf-covers.js"
        original = self.root / "asset.js"
        link.rename(original)
        link.symlink_to(original)
        result = run("doctor", "--json")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertFalse(report["checks"]["server"])
        self.assertFalse(report["checks"]["reader"])
        self.assertCountEqual(report["missing"], ["texview_core/word.py", "static/shelf-covers.js"])
        self.assertEqual(json.loads(run("check", ".", "--json").stdout)["main"], "main.tex")
        broken = run("list", ".", "--json")
        self.assertNotEqual(broken.returncode, 0)
        self.assertIn(b"doctor", broken.stderr)
        self.assertNotIn(b"Traceback", broken.stderr)
        self.assertFalse((self.root / "state").exists())
