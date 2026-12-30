import base64
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/wd-project-context/scripts"))
import context

CHANGE = "evaluation/mock-server/handler.py"
TERMS = "packs/evaluation/terms.md"
BOUNDARY = "packs/simulator/boundaries.md"
WEB = "packs/frontend/display.md"
PLAN = "work/EVAL-42/plan.md"


def git(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.check_output(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "core.hooksPath=" + os.devnull,
            *args,
        ],
        env=env,
        text=True,
    ).strip()


def setup(root):
    repo = root / "test knowledge"
    config = {
        "project": "example/product",
        "source": {"git": repo.name, "ref": "HEAD"},
        "areas": {
            "evaluation": {"on": ["evaluation/"], "docs": [TERMS]},
            "simulator": {
                "on": ["evaluation/mock-server/", "shared/simulation.py"],
                "docs": [TERMS, BOUNDARY],
            },
            "frontend": {"on": ["apps/web/"], "docs": [WEB]},
        },
        "tasks": {"EVAL-42": PLAN},
    }
    ws = root / "example.json"
    ws.write_text(json.dumps(config))
    for rel in (TERMS, BOUNDARY, WEB, PLAN, "archive/EVAL-17/plan.md"):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text("Example " + rel)
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "fixture")
    return ws, repo


def names(selection):
    return [doc["path"] for doc in selection["documents"]]


class Selection(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws, self.repo = setup(Path(tmp.name))
        self.cfg = json.loads(self.ws.read_bytes())

    def save(self):
        self.ws.write_text(json.dumps(self.cfg))

    def test_standalone_cli(self):
        out = subprocess.check_output(
            [sys.executable, "-B", context.__file__, str(self.ws), "--changed", CHANGE],
            cwd=self.repo,
        )
        self.assertEqual(json.loads(out), context.load(self.ws, changed=[CHANGE]))

    def test_validation_does_not_need_source(self):
        self.cfg["source"]["git"] = "unprovisioned"
        self.save()
        with patch("context._run", side_effect=AssertionError("unexpected source access")):
            self.assertEqual(context.validate(self.ws), self.cfg)
            self.assertEqual(names(context.load(self.ws)), [])

    def test_each_area_is_validated_before_reads(self):
        area = self.cfg["areas"]["frontend"]
        with patch("context._run", side_effect=AssertionError("unexpected source access")):
            for bad in (
                {"on": ["web/"], "docs": ["archive/EVAL-17/plan.md"]},
                {"on": "web/", "docs": [WEB]},
                {"on": ["web/"], "docs": ["packs/../work/EVAL-42/plan.md"]},
                {"on": ["web/"], "docs": [WEB], "except": "apps/web/private/"},
                {"on": [None], "docs": [WEB]},
            ):
                self.cfg["areas"]["frontend"] = bad
                self.save()
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    context.load(self.ws, pr=1)
            self.cfg["areas"]["frontend"] = area
            self.cfg["tasks"]["EVAL-42"] = "packs/frontend/display.md"
            self.save()
            with self.assertRaises(ValueError):
                context.load(self.ws, changed=[CHANGE])

    def test_reject_malformed_sources(self):
        for source in (
            {"git": 42, "ref": "HEAD"},
            {"git": "repo", "ref": "HEAD~2"},
            {"github": "org/repo/../other", "ref": "main"},
            {"git": "repo", "github": "org/a", "ref": "main"},
            {"github": "org/api", "ref": "main@{yesterday}"},
        ):
            self.cfg["source"] = source
            self.save()
            with self.subTest(source=source), self.assertRaises(ValueError):
                context.validate(self.ws)

    def test_reject_duplicate_keys(self):
        self.ws.write_text('{"tasks": {}, ' + self.ws.read_text()[1:])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            context.validate(self.ws)

    def test_pinned_commit_must_be_exact(self):
        git(self.repo, "tag", "-a", "review", "-m", "tag object")
        tag = git(self.repo, "rev-parse", "refs/tags/review")
        with self.assertRaises(ValueError):
            context.load(self.ws, changed=[CHANGE], revision=tag)

    def test_zero_bytes_and_invalid_utf8(self):
        path = self.repo / TERMS
        for value in (b"secret\x00", b"\xff"):
            path.write_bytes(value)
            git(self.repo, "add", ".")
            git(self.repo, "commit", "-qm", "non-text")
            with self.assertRaises(ValueError):
                context.load(self.ws, changed=[CHANGE])

    def test_shared_and_specific(self):
        got = context.load(self.ws, changed=[CHANGE, CHANGE, "unknown.py"])
        self.assertEqual(names(got), [TERMS, BOUNDARY])
        self.assertEqual(got["unmatched"], ["unknown.py"])
        self.assertEqual(got["revision"], git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual(len(got["documents"][0]["why"]), 2)

    def test_explicit(self):
        self.assertEqual(
            names(context.load(self.ws, use=["simulator"], task="EVAL-42")), [TERMS, BOUNDARY, PLAN]
        )
        for task in ("EVAL-17", "../archive", "EVAL-999"):
            with self.assertRaises(ValueError):
                context.load(self.ws, task=task)

    def test_path_boundary(self):
        self.assertEqual(
            names(context.load(self.ws, changed=["evaluation/mock-server-v2/item"])), [TERMS]
        )
        self.assertEqual(
            names(context.load(self.ws, changed=["shared/simulation.py"])), [TERMS, BOUNDARY]
        )
        with patch("context._run", side_effect=AssertionError("No source reads expected")):
            for path in ["apps/web2/index.js", "work/EVAL-42/plan.md", "workspace.json"]:
                self.assertEqual(names(context.load(self.ws, changed=[path])), [])

    def test_cross_area(self):
        got = context.load(self.ws, changed=["apps/web/view.ts", CHANGE])
        self.assertEqual(names(got), [TERMS, BOUNDARY, WEB])

    def test_invalid_inputs(self):
        for bad in ["../file", "/etc/file", ".git/config", "x/../x", "foo\\bar", "a\nb"]:
            with self.assertRaises(ValueError):
                context.load(self.ws, changed=[bad])
        with self.assertRaises(ValueError):
            context.load(self.ws, revision="main", changed=[CHANGE])
        with self.assertRaises(ValueError):
            context.load(self.ws, use=["archive"])
        self.cfg["areas"]["evaluation"]["docs"] = ["packs/../archive/EVAL-17/plan.md"]
        self.save()
        with self.assertRaises(ValueError):
            context.load(self.ws, changed=[CHANGE])

    def test_symlink_excluded(self):
        doc = self.repo / TERMS
        doc.unlink()
        try:
            doc.symlink_to("../../work/EVAL-42/plan.md")
        except OSError:
            self.skipTest("Symlinks unavailable")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "link")
        with self.assertRaisesRegex(ValueError, "regular"):
            context.load(self.ws, changed=[CHANGE])

    def test_no_partial_result(self):
        self.cfg["areas"]["simulator"]["docs"] = ["packs/simulator/missing.md"]
        self.save()
        with self.assertRaisesRegex(ValueError, "Missing"):
            context.load(self.ws, changed=[CHANGE])

    def test_budget(self):
        with patch("context.MAX_BYTES", 40), self.assertRaisesRegex(ValueError, "budget"):
            context.load(self.ws, changed=[CHANGE])

    def test_pin(self):
        original = context.load(self.ws, changed=[CHANGE])
        (self.repo / TERMS).write_text("Updated terminology")
        self.assertEqual(context.load(self.ws, changed=[CHANGE]), original)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "update")
        self.assertNotEqual(context.load(self.ws, changed=[CHANGE]), original)
        self.assertEqual(
            context.load(self.ws, changed=[CHANGE], revision=original["revision"]), original
        )

    def test_rename_between_areas(self):
        state = {"base": {"sha": "f" * 40}, "head": {"sha": "a" * 40}, "changed_files": 1}
        entry = {"filename": "apps/web/new.ts", "previous_filename": CHANGE, "status": "renamed"}
        with patch("context._api", side_effect=[state, [entry], state]):
            result = context.load(self.ws, pr=10)
        self.assertEqual(result["pr"]["head"], "a" * 40)
        self.assertEqual(names(result), [TERMS, BOUNDARY, WEB])

    def test_pr_paging(self):
        state = {"base": {"sha": "f" * 40}, "head": {"sha": "a" * 40}, "changed_files": 101}
        rows = [{"filename": f"other/{i}", "status": "modified"} for i in range(100)]
        with patch(
            "context._api",
            side_effect=[state, rows, [{"filename": CHANGE, "status": "removed"}], state],
        ):
            result = context.load(self.ws, pr=10)
        self.assertEqual(names(result), [TERMS, BOUNDARY])
        self.assertEqual(len(result["unmatched"]), 100)

    def test_incomplete_or_changed_pr(self):
        state = {"base": {"sha": "f" * 40}, "head": {"sha": "a" * 40}, "changed_files": 1}
        for sequence in (
            [state, [], state],
            [dict(state, changed_files=3001)],
            [state, [{"filename": CHANGE, "status": "added"}], dict(state, head={"sha": "b" * 40})],
        ):
            with patch("context._api", side_effect=sequence), self.assertRaises(ValueError):
                context.load(self.ws, pr=10)

    def test_remote_body_selection(self):
        self.cfg["source"] = {"github": "example/knowledge", "ref": "main"}
        self.save()

        def item(name, oid, is_dir=False):
            return {
                "path": name,
                "sha": oid * 40,
                "mode": "040000" if is_dir else "100644",
                "size": 3,
            }

        directory = {
            "ref/heads/main": {"object": {"sha": "a" * 40}},
            "commits/" + "a" * 40: {"tree": {"sha": "b" * 40}},
            "trees/" + "b" * 40: {"tree": [item("packs", "c", True), item("work", "9", True)]},
            "trees/"
            + "c"
            * 40: {
                "tree": [
                    item("evaluation", "d", True),
                    item("simulator", "e", True),
                    item("frontend", "8", True),
                ]
            },
            "trees/" + "d" * 40: {"tree": [item("terms.md", "1"), item("other.md", "3")]},
            "trees/" + "e" * 40: {"tree": [item("boundaries.md", "2")]},
        }
        for oid in "12":
            directory["blobs/" + oid * 40] = {
                "encoding": "base64",
                "sha": oid * 40,
                "content": base64.b64encode(b"abc").decode(),
            }
        requests = []

        def api(repo, endpoint):
            self.assertEqual(repo, "example/knowledge")
            requests.append(endpoint)
            return directory[endpoint.removeprefix("git/")]

        with patch("context._api", side_effect=api):
            result = context.load(self.ws, changed=[CHANGE])
            self.assertEqual(names(result), [TERMS, BOUNDARY])
            self.assertEqual(result["revision"], "a" * 40)
            self.assertEqual(
                [e for e in requests if "blobs/" in e],
                ["git/blobs/" + "1" * 40, "git/blobs/" + "2" * 40],
            )
            directory["trees/" + "d" * 40]["truncated"] = True
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                context.load(self.ws, changed=[CHANGE])


if __name__ == "__main__":
    unittest.main()
