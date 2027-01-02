"""Offline release comparisons on a synthetic Git catalog and disposable POSIX host."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_checks import REPO, WORKFLOW, SCRIPT as CHECKS, snapshot


SCRIPT = CHECKS.with_name("release.py")
MANUAL = "workflow_dispatch"
PR = "pull_request"
NATIVE = "native (macos-latest, 3.11)"
PYTHON = [sys.executable, "-ISB"]


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "catalog"
        self.repo.mkdir()
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="")
        self.git("init", "-q")
        self.files = {f"wd-{name}/SKILL.md": "fixture" for name in
                      ("portfolio", "workspace", "pr-review", "context", "meta-skill-loop")}
        self.files["deploy/t3/host.py"] = "#!/bin/sh\ntouch executed\n"
        self.populate(self.repo, staged=False)
        self.git("add", ".")
        self.tree = self.git("write-tree")
        self.head = self.git("commit-tree", self.tree, "-m", "reviewed")
        self.squash = self.git("commit-tree", self.tree, "-m", "merged")
        self.hub = self.root / ".local/home/.wendao-skills"
        for directory in (self.hub.parent.parent, self.hub.parent, self.hub):
            directory.mkdir(mode=0o700)
        self.stage = self.hub / self.squash
        self.populate(self.stage, staged=True)
        self.pin = self.root / "toolkit.commit"
        self.pin.write_text(self.squash + "\n")
        self.pin.chmod(0o600)
        self.active = self.hub / "active"
        self.active.symlink_to(self.squash)
        self.args = ["--root", self.root, "--catalog", self.repo, "--repo", REPO, "--pr", "7",
                     "--head", self.head, "--squash", self.squash, "--tree", self.tree,
                     "--expect", PR, WORKFLOW, "package", "--expect", MANUAL, WORKFLOW, NATIVE]
        self.reports = [self.observe(PR), self.observe(MANUAL)]

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=t@example.invalid",
                                        "-C", self.repo, *args], env=self.env, text=True, stderr=subprocess.PIPE).strip()

    def populate(self, root, staged):
        for name, content in self.files.items():
            executable = name.startswith("deploy/")
            path = root / name if staged or executable else root / "skills" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            path.chmod(0o500 if executable else 0o400)
        if staged:
            for directory in [root, *root.rglob("*")]:
                if directory.is_dir():
                    directory.chmod(0o500)
                    self.addCleanup(directory.chmod, 0o700)

    def observe(self, event, *, workflow=WORKFLOW, associated=True, native="success", require_package=False):
        data = snapshot()
        data["pr"]["head"]["sha"] = self.head
        run = data["runs"]["workflow_runs"][0]
        run.update(head_sha=self.head, event=event, path=workflow)
        if not associated or event == MANUAL:
            run["pull_requests"] = []
        if event == MANUAL:
            run["id"] += 1
            data["jobs"]["jobs"][1].update(name=NATIVE, conclusion=native)
        for job in data["jobs"]["jobs"]:
            job.update(head_sha=self.head, run_id=run["id"])
        extra = ["--require", "package"] if require_package else []
        proc = subprocess.run([*PYTHON, CHECKS, "--repo", REPO, "--pr", "7", "--head", self.head,
                               "--workflow", workflow, "--event", event,
                               "--require", "package" if event == PR else NATIVE, *extra],
                              input=json.dumps(data), text=True, capture_output=True, timeout=5)
        self.assertIn(proc.returncode, (0, 1), proc.stderr)
        return json.loads(proc.stdout)

    def invoke(self, code, *, reports=None, args=None, raw=None):
        if raw is None:
            raw = json.dumps(self.reports if reports is None else reports)
        proc = subprocess.run([*PYTHON, SCRIPT, *(self.args if args is None else args)], cwd=self.root,
                              env=self.env, text=True, capture_output=True, input=raw, timeout=10)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertFalse((self.root / "executed").exists())
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        if code == 2:
            self.assertFalse(proc.stdout)
            return
        return json.loads(proc.stdout)

    def test_green_pr_without_manual_evidence(self):
        result = self.invoke(1, reports=self.reports[:1])
        self.assertEqual(result["host"]["stage"], "match")
        self.assertEqual([row["status"] for row in result["ci"]], ["passed", "missing"])

    def test_singleton_flags_cannot_override_release_inputs(self):
        self.invoke(0)
        for flag, value in (("--root", self.repo), ("--catalog", self.root),
                            ("--repo", "another/project"), ("--pr", "8"),
                            ("--head", "1" * 40), ("--squash", "1" * 40), ("--tree", "1" * 40)):
            extra = [flag, value]
            for args in (extra + self.args, self.args + extra):
                with self.subTest(flag=flag, prepended=args[:2] == extra):
                    self.invoke(2, args=args)
        self.invoke(2, args=self.args + ["--tree", self.tree])

    def test_workflow_path_matches_checks_cli(self):
        workflow = ".github/workflows/test build.yml"
        reports = [self.observe(event, workflow=workflow) for event in (PR, MANUAL)]
        self.assertEqual([row["status"] for row in reports], ["passed", "passed"])
        self.invoke(0, reports=reports, args=[workflow if x == WORKFLOW else x for x in self.args])
        self.invoke(2, reports=reports)

    def test_separate_matching_runs_and_install(self):
        result = self.invoke(0, reports=self.reports[::-1])
        self.assertEqual(result["host"], dict(pin="match", active="match", stage="match"))
        self.assertEqual(result["ci"][0]["skipped"], ["native"])
        self.assertEqual([row["run"] for row in result["ci"]], [41, 42])
        args = self.args + ["--expect", MANUAL, WORKFLOW, "package"]
        reports = [self.reports[0], self.observe(MANUAL, require_package=True)]
        self.invoke(0, args=args, reports=reports)
        del reports[1]["jobs"]["package"]
        self.invoke(2, args=args, reports=reports)

    def test_no_inferred_pr_association_or_skipped_native_credit(self):
        lost = self.observe(PR, associated=False)
        result = self.invoke(1, reports=[lost, self.reports[1]])
        self.assertEqual(result["ci"][0]["reason"], "run has no PR association")
        self.assertEqual(result["ci"][1]["status"], "passed")
        skipped = self.observe(MANUAL, native="skipped")
        result = self.invoke(1, reports=[self.reports[0], skipped])
        self.assertEqual(result["ci"][1]["status"], "skipped")
        self.assertEqual(result["ci"][1]["skipped"], [NATIVE])
        self.assertEqual(result["host"]["stage"], "match")

    def test_independent_requirements_and_complete_run_identity(self):
        pr, manual = self.reports
        for change in [dict(repo="elsewhere/project"), dict(pr=7.0), dict(head=self.squash),
                       dict(workflow=".github/workflows/test.yml"), dict(event="push"),
                       dict(required=[]), dict(required=["package"]), dict(jobs={"package": "success"}),
                       dict(jobs={NATIVE: "skipped"}), dict(missing=[NATIVE]), dict(conclusion="failure"),
                       dict(attempt=True), dict(run=42.0), dict(url="unbound"),
                       dict(run=pr["run"], url=pr["url"])]:
            with self.subTest(change=change):
                self.invoke(2, reports=[pr, dict(manual, **change)])
        self.invoke(2, reports=[pr, pr])
        self.invoke(2, reports=[pr, {"status": "passed"}])
        self.invoke(2, reports=[pr, {k: manual[k] for k in
                                     ("repo", "pr", "head", "workflow", "event", "required", "status")}])
        self.invoke(2, args=self.args[:-4])
        self.invoke(2, args=self.args + ["--expect", MANUAL, WORKFLOW, "another required job"])

    def test_both_commits_must_have_the_approved_tree(self):
        (self.repo / "unrelated").write_text("different tree")
        self.git("add", ".")
        other = self.git("write-tree")
        # Current worktree and index are irrelevant.
        self.invoke(0)
        result = self.invoke(1, args=[other if x == self.tree else x for x in self.args])
        self.assertEqual(result["squash_tree"], "mismatch")
        self.assertEqual(result["host"]["stage"], "unverified")
        head = self.git("commit-tree", other, "-m", "different head")
        result = self.invoke(1, args=[head if x == self.head else x for x in self.args],
                             reports=[dict(row, head=head) for row in self.reports])
        self.assertEqual(result["head_tree"], "mismatch")
        self.assertEqual(result["host"]["stage"], "match")
        self.invoke(1, args=[self.tree if x == self.squash else x for x in self.args])
        self.invoke(2, args=[self.head if x == self.squash else x for x in self.args])

    def test_pin_and_pointer_are_independent_of_staged_bytes(self):
        self.pin.write_text(self.head)
        result = self.invoke(1)
        self.assertEqual(result["host"], dict(pin="mismatch", active="match", stage="match"))
        self.assertEqual(self.pin.read_text(), self.head)
        self.pin.write_text(self.squash)
        for pointer in (self.head, str(self.stage), "./" + self.squash):
            self.active.unlink()
            self.active.symlink_to(pointer)
            result = self.invoke(1)
            self.assertEqual(result["host"], dict(pin="match", active="mismatch", stage="match"))
            self.assertEqual(os.readlink(self.active), pointer)
        self.active.unlink()
        self.active.write_text(self.squash)
        self.assertEqual(self.invoke(1)["host"]["active"], "unverified")

    def test_redirected_and_nonregular_inputs(self):
        private = self.root / "copy"
        self.pin.rename(private)
        self.pin.symlink_to(private)
        self.assertEqual(self.invoke(1)["host"]["pin"], "unverified")
        self.pin.unlink()
        os.mkfifo(self.pin)
        self.assertEqual(self.invoke(1)["host"]["pin"], "unverified")
        self.pin.unlink()
        private.rename(self.pin)
        redirected = self.hub.with_name("other")
        self.hub.rename(redirected)
        self.hub.symlink_to(redirected)
        self.assertEqual(self.invoke(1)["host"], dict(pin="match", active="unverified", stage="unverified"))

    def test_stage_drift_does_not_change_ci_evidence_or_repair_files(self):
        path = self.stage / "deploy/t3/host.py"
        path.chmod(0o700)
        self.assertEqual(self.invoke(1)["host"]["stage"], "unverified")
        path.write_text("#!/bin/sh\ntouch executed # changed\n")
        path.chmod(0o500)
        result = self.invoke(1)
        self.assertEqual(result["host"]["stage"], "mismatch")
        self.assertEqual([row["status"] for row in result["ci"]], ["passed", "passed"])
        self.assertIn("changed", path.read_text())
        path.parent.chmod(0o700)
        path.unlink()
        path.parent.chmod(0o500)
        self.invoke(1)
        path.parent.chmod(0o700)
        path.symlink_to(self.repo / "deploy/t3/host.py")
        path.parent.chmod(0o500)
        self.invoke(1)

    def test_extra_file_and_hard_link(self):
        folder = self.stage / "wd-context"
        folder.chmod(0o700)
        extra = folder / ".hidden"
        extra.touch()
        folder.chmod(0o500)
        self.invoke(1)
        folder.chmod(0o700)
        extra.unlink()
        folder.chmod(0o500)
        os.link(folder / "SKILL.md", self.root / "linked")
        self.invoke(1)

    def test_help_and_invalid_inputs(self):
        help_text = subprocess.check_output([*PYTHON, SCRIPT, "--help"], text=True, timeout=5)
        self.assertIn("--expect", help_text)
        for raw in ("{}", "not JSON", '[{"status":"passed","status":"passed"}]', " " * (2**21 + 1)):
            self.invoke(2, raw=raw)
        for value in ("a" * 7, "0" * 40, "A" * 40):
            self.invoke(2, args=[value if x == self.tree else x for x in self.args])
