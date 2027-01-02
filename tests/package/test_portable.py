"""Small native-platform check. No account, Git history or provider needed."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILLS = Path(__file__).resolve().parents[2] / "skills"
sys.path.insert(0, str(SKILLS / "wd-context/scripts"))
import context


class PortableTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="clean host ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def test_each_installed_cli_can_explain_itself_without_site_packages(self):
        for name, folder, programs in (
            ("wd-context", "scripts", ("brief.py", "context.py", "lesson.py",
                                       "export_lesson.py", "govern.py", "readback.py")),
            ("wd-workspace", "scripts", ("workspace.py",)),
            ("wd-portfolio", "", ("coverage.py", "pressure.py")),
        ):
            copy = shutil.copytree(SKILLS / name, self.home / name)
            for program in programs:
                with self.subTest(program=program):
                    run = subprocess.run(
                        [sys.executable, "-IBS", copy / folder / program, "--help"],
                        cwd=self.home, stdin=subprocess.DEVNULL, capture_output=True, timeout=10,
                    )
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertIn(b"--help", run.stdout)
        self.assertFalse(list(self.home.rglob("__pycache__")))

    def test_workspace_examples_match_reader_without_a_knowledge_checkout(self):
        assets = SKILLS / "wd-workspace/assets"
        path = self.home / "workspace.json"
        shutil.copyfile(assets / "workspace.json", path)
        pin = hashlib.sha256(path.read_bytes()).hexdigest()
        cases = json.loads((assets / "routes.json").read_bytes())
        self.assertTrue(cases)
        for case in cases:
            with self.subTest(paths=case["changed"]):
                result = context.preview(path, changed=case["changed"], expected_map_sha256=pin)
                self.assertEqual([x["path"] for x in result["documents"]], case["documents"])
                self.assertEqual(result["unmatched"], case["unmatched"])
                self.assertIsNone(result["revision"])
                self.assertFalse(any("text" in x for x in result["documents"]))
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            context.preview(path, changed=cases[0]["changed"], expected_map_sha256=pin)
