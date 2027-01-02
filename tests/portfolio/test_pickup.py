"""Disposable cross-agent handoffs. No host, account or live repository."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

SKILL = Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio"
HEAD = "a" * 40
WORKSPACE = dict(version=1, project="example/service", workspace_sha256="b" * 64,
                 binding="verified", route_cases=0, knowledge="unverified")
HANDOFF = dict(version=1, id="DOC-1", project="example/service", workspace_sha256="b" * 64,
               head=HEAD, revision=4, owner="Coordinator", state="Active", held=False,
               scope=["docs/api.md"], from_agent="run-1", to_agent="run-2")


def current(**changes):
    return {**HANDOFF, "observed_at": int(time.time()), "writers": [], **changes}


class PickupCLI(unittest.TestCase):
    def invoke(self, observation, handoff=None, workspace=WORKSPACE, agent="run-2", head=HEAD):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, data in (("check", workspace), ("current", observation)):
                (root / name).write_text(json.dumps(data), encoding="utf-8")
            before = {p.name: p.read_bytes() for p in root.iterdir()}
            result = subprocess.run(
                [sys.executable, "-IB", SKILL / "pickup.py", "--workspace-check", "check",
                 "--current", "current", "--agent", agent, "--head", head],
                input=json.dumps(HANDOFF) if handoff is None else handoff,
                text=True, capture_output=True, cwd=root, timeout=5,
            )
            self.assertEqual(before, {p.name: p.read_bytes() for p in root.iterdir()})
            return result

    def test_fresh_transfer(self):
        result = self.invoke(current())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("match", result.stdout)

    def test_previous_writer_still_running(self):
        result = self.invoke(current(writers=["run-1"]))
        self.assertEqual(result.returncode, 2)
        self.assertIn("writer", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_independent_inputs_override_matching_claims(self):
        for change in (dict(agent="run-1"), dict(agent="run-3"), dict(head="c" * 40),
                       dict(workspace=dict(WORKSPACE, project="other")),
                       dict(workspace=dict(WORKSPACE, workspace_sha256="c" * 64)),
                       dict(workspace=dict(WORKSPACE, binding="unknown")),
                       dict(workspace=dict(WORKSPACE, version=True)), dict(workspace={})):
            with self.subTest(change=change):
                result = self.invoke(current(), **change)
                self.assertEqual(result.returncode, 2)
                self.assertIn("Pickup refused", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_bad_packets_never_echo_content(self):
        valid = json.dumps(HANDOFF)
        for packet in ("[", "null", valid + valid, " " * 32768 + valid,
                       '{"held":true,' + valid[1:], '{"owner":"PRIVATE",' + valid[1:],
                       json.dumps(dict(HANDOFF, extra="PRIVATE"))):
            with self.subTest(prefix=packet[:12]):
                result = self.invoke(current(), packet)
                self.assertEqual(result.returncode, 2)
                self.assertIn("Pickup refused", result.stderr)
                self.assertNotIn("PRIVATE", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_workspace_check_on_disposable_checkout(self):
        import hashlib
        import os

        tool = SKILL.parent / "wd-workspace"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_ALLOW_PROTOCOL="",
                       GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
            for name in ("service", "knowledge"):
                subprocess.run(["git", "init", "-q", name], cwd=root, env=env, check=True)
            raw = (tool / "assets/workspace.json").read_bytes()
            (root / "workspace.json").write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            summary = subprocess.check_output(
                [sys.executable, "-IB", tool / "scripts/workspace.py", "check",
                 "--project", HANDOFF["project"], "--expect-map", digest],
                cwd=root / "service", env=env, timeout=10,
            )
            result = self.invoke(current(workspace_sha256=digest),
                                 json.dumps(dict(HANDOFF, workspace_sha256=digest)),
                                 json.loads(summary))
            self.assertEqual(result.returncode, 0, result.stderr)


class PickupChecks(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(SKILL))
        self.addCleanup(sys.path.remove, str(SKILL))
        import pickup
        self.check = pickup.check
        self.now = 1800000000
        self.seen = current(observed_at=self.now)

    def verify(self, handoff=HANDOFF, **changes):
        self.check(handoff, {**self.seen, **changes}, WORKSPACE, "run-2", HEAD, self.now)

    def test_freshness_boundaries_and_incomplete_writer_coverage(self):
        self.verify(observed_at=self.now - 300)
        for stamp in (self.now - 301, self.now + 1, None, True, float(self.now)):
            with self.subTest(stamp=stamp), self.assertRaisesRegex(ValueError, "observation"):
                self.verify(observed_at=stamp)
        for writers in (None, False, {}, "", ["run-2"], ["other"], ["old", "other"]):
            with self.subTest(writers=writers), self.assertRaisesRegex(ValueError, "writer"):
                self.verify(writers=writers)

    def test_missing_evidence(self):
        for index, data in enumerate((HANDOFF, self.seen, WORKSPACE)):
            for key in data:
                args = [HANDOFF, self.seen, WORKSPACE]
                args[index] = data.copy()
                del args[index][key]
                with self.subTest(index=index, key=key), self.assertRaises(ValueError):
                    self.check(*args, "run-2", HEAD, self.now)

    def test_each_handoff_claim_must_agree(self):
        conflicts = dict(version=True, id="DOC-2", project="another", workspace_sha256="c" * 64,
                         head="c" * 40, owner="Other", revision=3, state="Review", held=True,
                         from_agent="old-run", to_agent="new-run", scope=["docs/api.md", "x"])
        for key, value in conflicts.items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.verify({**HANDOFF, key: value})
        for change in (dict(held=0), dict(revision=4.0)):
            with self.assertRaises(ValueError):
                self.verify({**HANDOFF, **change})

    def test_even_matching_unsafe_claims_fail(self):
        changes = [dict(state="Done"), dict(state="Waiting"), dict(held=True), dict(held=0),
                   dict(owner=" "), dict(revision=True), dict(revision=0), dict(head="abc"),
                   dict(from_agent="run-2"), dict(from_agent=""), dict(id="")]
        for scope in ([], ["a", "a"], ["../a"], ["/a"], ["a//b"], [".git/config"],
                      ["docs/*"], ["a\\b"], [None], "docs/api.md"):
            changes.append(dict(scope=scope))
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.verify({**HANDOFF, **change}, **change)
