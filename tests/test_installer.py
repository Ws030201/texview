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
        self.assertEqual({p.name for p in self.target.iterdir()},{"SKILL.md","scripts","agents"})
        self.assertTrue((self.target/"agents/openai.yaml").is_file())
        for name in ("figures.js","reading.js","reading.css","paper-layout.js","feedback.js","records.js"):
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
