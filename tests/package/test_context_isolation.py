"""Two independent products using the same checkout, worktree and task names."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/wd-project-context/scripts"))
import brief
from test_context import git
from test_context_sessions import save


CHANGE = "evaluation/simulator/session.py"
MISS = "evaluation-old/simulator/session.py"
RULE = "packs/rule.md"
PLAN = "work/release.md"


class ProjectIsolation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CONTEXT_WORKSPACE", None)
        self.harbor = self.create(
            "harbor", "def clearance(depth, draft): return depth - draft",
            "evaluation/simulator/", "Leave a metre under the keel", "Recheck low tide",
        )
        self.gallery = self.create(
            "gallery", "def exposure(lux, hours): return lux * hours",
            CHANGE, "Track print exposure in lux hours", "Rotate the watercolours",
        )

    def create(self, domain, code, pattern, rule, plan):
        home = self.root / domain
        app, notes = home / "service", home / "knowledge"
        for repo in (app, notes):
            repo.mkdir(parents=True)
            git(repo, "init", "-qb", "main")
        (app / CHANGE).parent.mkdir(parents=True)
        (app / CHANGE).write_text(code)
        save(app, "product")
        detail = f"packs/{domain}.md"
        docs = {RULE: domain + " policy", detail: rule, PLAN: plan}
        for path, body in docs.items():
            (notes / path).parent.mkdir(exist_ok=True)
            (notes / path).write_text(body)
        revision = save(notes, "guidance")
        config = {
            "project": domain + "/service",
            "source": {"git": "knowledge", "ref": "HEAD"},
            "areas": {
                "project": {"on": ["evaluation/"], "docs": [RULE]},
                domain: {"on": [pattern], "docs": [RULE, detail]},
            },
            "tasks": {"release": PLAN},
        }
        (home / "workspace.json").write_text(json.dumps(config))
        brief.start_session(app, "launch", "release")
        return app, docs, revision

    def link(self, app, folder):
        tree = self.root / folder / "feature"
        git(app, "worktree", "add", "-q", "--detach", str(tree), "main")
        return tree

    def test_same_paths_sessions_and_tasks(self):
        for app, docs, revision in (self.harbor, self.gallery):
            domain = app.parent.name
            for repo in (app, self.link(app, domain + "-trees")):
                for writer in (False, True):
                    args = dict(session="launch", resume=writer, changed=[CHANGE, MISS])
                    preview = brief.read(repo, preview=True, **args)
                    loaded = brief.read(repo, **args)
                    expected = [p for p in docs if writer or p != PLAN]
                    for result in (preview, loaded):
                        self.assertEqual(result["project"], domain + "/service")
                        self.assertEqual(result["unmatched"], [MISS])
                        self.assertEqual([d["path"] for d in result["documents"]], expected)
                        self.assertEqual(result["documents"][0]["why"], [
                            {"area": "project", "example": CHANGE},
                            {"area": domain, "example": CHANGE},
                        ])
                        if not writer:
                            self.assertNotIn("release", json.dumps(result))
                            self.assertNotIn(docs[PLAN], json.dumps(result))
                    self.assertEqual(loaded["revision"], revision)
                    self.assertEqual([d["text"] for d in loaded["documents"]],
                                     [docs[p] for p in expected])

    def test_reused_checkout_and_worktree_name(self):
        # A replacement checkout reuses the old main path and Git's worktrees/feature ID.
        app = self.harbor[0]
        stale = self.link(app, "old")
        app.parent.rename(self.root / "retired")
        self.gallery[0].parent.rename(app.parent)
        fresh = self.link(app, "new")
        self.assertEqual(brief.read(fresh, session="launch")["project"], "gallery/service")
        for preview in (True, False):
            for writer in (False, True):
                with self.subTest(preview=preview, writer=writer), self.assertRaisesRegex(
                    ValueError, "worktree registration"
                ):
                    brief.read(stale, session="launch", resume=writer, preview=preview)
