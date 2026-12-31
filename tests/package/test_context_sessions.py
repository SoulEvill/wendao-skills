"""Cross-project routing and reproducibility. Only synthetic Git repositories are used."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2] / "skills/wd-project-context/scripts"
sys.path.insert(0, str(ROOT))
import brief
import context
from test_context import git


def save(repo, message):
    git(repo, "add", ".")
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


class Foundation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="two projects ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project, self.notes, self.config = self.create("one")
        self.link = self.root / "worktrees/feature"
        git(self.project, "worktree", "add", "-q", "-b", "feature", str(self.link), "main")

    def create(self, label):
        app = self.root / "products" / label
        home = self.root / "trusted" / label
        notes = home / "library"
        for repo in (app, notes):
            repo.mkdir(parents=True)
            git(repo, "init", "-q", "-b", "main")
        (app / "main.py").write_text("pass")
        save(app, "product")
        for path in ("packs/rule.md", "work/plan.md", "work/unrelated.md"):
            (notes / path).parent.mkdir(exist_ok=True)
            (notes / path).write_text(label + " " + path)
        save(notes, "knowledge")
        config = home / "workspace.json"
        config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "project": "example/" + label,
                    "checkout": os.path.relpath(app, home),
                    "source": {"git": "library", "ref": "refs/heads/main"},
                    "areas": {"project": {"docs": ["packs/rule.md"], "on": ["main.py"]}},
                    "tasks": {"ticket": "work/plan.md", "other": "work/unrelated.md"},
                }
            )
        )
        return app, notes, config

    def test_concurrent_projects_same_names_and_worktrees(self):
        other, _, second = self.create("two")
        with ThreadPoolExecutor(2) as pool:
            jobs = [
                pool.submit(brief.read, app, "ticket", workspace=config)
                for app, config in [(self.link, self.config), (other, second)]
            ]
        for label, job in zip(["one", "two"], jobs):
            result = job.result()
            self.assertEqual(result["version"], 1)
            self.assertEqual(
                [d["text"] for d in result["documents"]],
                [label + " packs/rule.md", label + " work/plan.md"],
            )
        with self.assertRaisesRegex(ValueError, "different project"):
            brief.read(other, workspace=self.config)
        self.assertEqual(git(self.link, "status", "--porcelain"), "")

    def test_reject_sibling_and_untrusted_or_bad_override(self):
        neighbor, _, _ = self.create("other")
        fallback = self.project.parent / "workspace.json"
        rules = json.loads(self.config.read_text())
        rules.update(checkout="one", source={"git": str(self.notes), "ref": "HEAD"})
        fallback.write_text(json.dumps(rules))
        self.assertEqual(brief.read(self.link)["project"], "example/one")
        with self.assertRaises(ValueError):
            brief.read(neighbor)
        with self.assertRaises(ValueError):
            brief.read(self.link, workspace=self.root / "missing")
        fake = self.link / "workspace.json"
        fake.write_text(fallback.read_text())
        with self.assertRaises(ValueError):
            brief.read(self.link, workspace=fake)

    def test_version_and_map_drift_fail_before_source_access(self):
        original = json.loads(self.config.read_text())
        for version in [0, 2, 1.0, True, None, "1"]:
            self.config.write_text(json.dumps(dict(original, version=version)))
            with self.assertRaisesRegex(ValueError, "version"):
                context.validate(self.config)
        self.config.write_text(json.dumps(original))
        brief.start_session(self.project, "audit", workspace=self.config)
        self.config.write_text(
            json.dumps(dict(original, source={"github": "example/other", "ref": "main"}))
        )
        with patch("context._api", side_effect=AssertionError("wrong source accessed")):
            with self.assertRaisesRegex(ValueError, "map changed"):
                brief.read(self.link, workspace=self.config, session="audit")

    def test_writer_reviewer_snapshot_and_new_session(self):
        session = brief.start_session(self.project, "job-1", "ticket", workspace=self.config)
        (self.notes / "packs/rule.md").write_text("updated")
        save(self.notes, "new rule")
        writer = brief.read(self.link, workspace=self.config, session="job-1", resume=True)
        reviewer = brief.read(self.project, workspace=self.config, session="job-1")
        self.assertEqual(writer["revision"], reviewer["revision"])
        self.assertEqual(writer["revision"], session["revision"])
        self.assertEqual(len(writer["documents"]), 2)
        self.assertEqual(len(reviewer["documents"]), 1)
        self.assertNotIn("work/", json.dumps(reviewer))
        self.assertNotIn("ticket", json.dumps(reviewer))
        self.assertEqual(
            brief.read(self.project, workspace=self.config)["documents"][0]["text"], "updated"
        )
        with self.assertRaises(ValueError):
            brief.read(self.project, "other", workspace=self.config, session="job-1")
        with self.assertRaises(ValueError):
            brief.start_session(self.project, "job-1", "other", workspace=self.config)
        with self.assertRaises(ValueError):
            brief.read(self.project, workspace=self.config, session="missing")
        for invalid in ("../../escape", ".", "", "/abs"):
            with self.assertRaises(ValueError):
                brief.start_session(self.project, invalid, workspace=self.config)
        self.assertEqual(git(self.notes, "status", "--porcelain"), "")

    def test_changed_paths_and_missing_guidance(self):
        matched = brief.read(self.link, workspace=self.config, changed=["main.py"])
        self.assertEqual(len(matched["documents"]), 1)
        gap = brief.read(self.link, workspace=self.config, changed=["unknown.py"])
        self.assertEqual(gap["unmatched"], ["unknown.py"])
        self.assertEqual(gap["documents"], [])

    def test_one_session_created_even_under_contention(self):
        def create(i):
            try:
                brief.start_session(self.link, "same", workspace=self.config)
                return 1
            except ValueError:
                return 0

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(create, range(4))), 1)
        self.assertEqual(
            len(brief.read(self.link, workspace=self.config, session="same")["documents"]), 1
        )

    def test_standalone_skill_in_empty_host_environment(self):
        export = self.root / "installed skill"
        shutil.copytree(ROOT.parent, export)
        self.assertTrue((export / "SKILL.md").is_file())
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.root),
            "CONTEXT_WORKSPACE": str(self.config),
        }
        command = [sys.executable, "-I", "-B", "-S", str(export / "scripts/brief.py")]

        def invoke(*args):
            return json.loads(
                subprocess.check_output(command + list(args), cwd=self.link, env=env, text=True)
            )

        pin = invoke("--start", "review", "--task", "ticket")
        writer = invoke("--session", "review", "--resume", "--json")
        reviewer = invoke("--session", "review", "--json")
        self.assertEqual(pin["revision"], reviewer["revision"])
        self.assertEqual(pin["revision"], writer["revision"])
        self.assertNotIn("work/", json.dumps(reviewer))
        self.assertNotIn("unrelated", json.dumps(writer))
        self.assertEqual(writer["documents"][-1]["path"], "work/plan.md")
        self.assertNotIn(str(self.root), json.dumps(writer))

    def test_map_changed_between_binding_and_read(self):
        config = self.config
        original = context.load

        def swap(*args, **kwargs):
            config.write_text(config.read_text() + " ")
            return original(*args, **kwargs)

        with patch("context.load", side_effect=swap), patch(
            "context._Git", side_effect=AssertionError("wrong map was used")
        ):
            with self.assertRaisesRegex(ValueError, "map changed"):
                brief.read(self.link, workspace=config)

    def test_invalid_environment_binding_never_falls_back(self):
        rules = json.loads(self.config.read_text())
        rules.update(checkout="one", source={"git": str(self.notes), "ref": "HEAD"})
        (self.project.parent / "workspace.json").write_text(json.dumps(rules))
        with patch.dict(os.environ, {"CONTEXT_WORKSPACE": str(self.root / "missing.json")}):
            with self.assertRaises(ValueError):
                brief.read(self.project)
