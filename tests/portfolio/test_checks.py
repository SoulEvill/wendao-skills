"""Synthetic GitHub Actions observations. No credentials or host access."""
import json
from pathlib import Path
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / "skills/wd-portfolio/checks.py"
REPO = "example/project"
HEAD = "a" * 40
OLD = "b" * 40
WORKFLOW = ".github/workflows/ci.yml"


def snapshot():
    pr = dict(number=7, base=dict(repo=dict(full_name=REPO)), head=dict(sha=HEAD))
    run = dict(id=41, run_number=5, run_attempt=1, head_sha=HEAD, event="pull_request",
               repository=dict(full_name=REPO), path=WORKFLOW, pull_requests=[dict(number=7)],
               status="completed", conclusion="success")
    job = dict(id=60, run_id=41, run_attempt=1, head_sha=HEAD, name="package",
               status="completed", conclusion="success")
    native = dict(job, id=61, name="native", conclusion="skipped")
    return dict(pr=pr, runs=dict(total_count=1, workflow_runs=[run]),
                jobs=dict(total_count=2, jobs=[job, native]))


class CheckTests(unittest.TestCase):
    def invoke(self, data, *required, event="pull_request"):
        args = [sys.executable, "-IB", SCRIPT, "--repo", REPO, "--pr", "7", "--head", HEAD,
                "--workflow", WORKFLOW, "--event", event, "--require", "package"]
        for name in required:
            args.extend(["--require", name])
        return subprocess.run(args, input=json.dumps(data), text=True, capture_output=True,
                              timeout=5)

    def check(self, data, status, *required, event="pull_request"):
        result = self.invoke(data, *required, event=event)
        self.assertEqual(result.returncode, 0 if status == "passed" else 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], status, report)
        return report

    def test_green_run_cannot_replace_missing_job(self):
        data = snapshot()
        data["jobs"]["jobs"].pop(0)
        data["jobs"]["total_count"] = 1
        self.assertEqual(self.check(data, "missing")["missing"], ["package"])

    def test_optional_native_skip_is_visible(self):
        result = self.check(snapshot(), "passed")
        self.assertEqual(result["jobs"], {"package": "success", "native": "skipped"})
        self.assertEqual(result["head"], HEAD)
        self.assertEqual((result["run"], result["attempt"]), (41, 1))

    def test_exact_target(self):
        for changes, status in [
            (dict(repository=dict(full_name="other/project")), "missing"),
            (dict(path=".github/workflows/other.yml"), "missing"),
            (dict(event="push"), "missing"),
            (dict(event="workflow_dispatch"), "missing"),
            (dict(pull_requests=[dict(number=8)]), "missing"),
            (dict(pull_requests=[]), "missing"),
            (dict(head_sha=OLD), "stale"),
        ]:
            with self.subTest(changes=changes):
                data = snapshot()
                data["runs"]["workflow_runs"][0].update(changes)
                self.check(data, status)
        for changes, status in [(dict(number=8), "conflict"), (dict(head=dict(sha=OLD)), "stale"),
                                (dict(base=dict(repo=dict(full_name="other/project"))), "conflict")]:
            data = snapshot()
            data["pr"].update(changes)
            self.check(data, status)

    def test_no_cross_event_or_partial_matrix_credit(self):
        names = [f"native ({os}-latest, {py})" for os in ("macos", "windows")
                 for py in ("3.11", "3.14")]
        data = snapshot()
        self.check(data, "skipped", "native")
        self.check(data, "missing", *names)
        data["runs"]["workflow_runs"][0].update(event="workflow_dispatch", pull_requests=[])
        page = data["jobs"]
        package = page["jobs"][0]
        page["jobs"] = [package] + [dict(package, name=name, id=70+i)
                                    for i, name in enumerate(names)]
        page["total_count"] = 5
        self.check(data, "passed", *names, event="workflow_dispatch")
        page["jobs"][-1]["conclusion"] = "skipped"
        self.check(data, "skipped", *names, event="workflow_dispatch")
        page["jobs"].pop()
        page["total_count"] -= 1
        self.assertEqual(self.check(data, "missing", *names, event="workflow_dispatch")["missing"],
                         [names[-1]])

    def test_latest_number_then_attempt_without_borrowing_jobs(self):
        data = snapshot()
        page = data["runs"]
        run = page["workflow_runs"][0]
        page["workflow_runs"] = [dict(run, run_attempt=2), run,
                                 dict(run, id=30, run_number=4, run_attempt=8, conclusion="failure")]
        page["total_count"] = 3
        self.check(data, "stale")
        job = data["jobs"]["jobs"][0]
        job.update(run_attempt=2)
        self.assertEqual(self.check(data, "passed")["jobs"], {"package": "success"})
        job.update(run_attempt=3)
        self.check(data, "stale")
        data["jobs"] = dict(total_count=0, jobs=[])
        page["workflow_runs"].append(dict(run, id=42, run_number=6, status="queued", conclusion=None))
        page["total_count"] += 1
        self.assertEqual(self.check(data, "pending")["run"], 42)

    def test_incomplete_newer_run_cannot_expose_older_success(self):
        for field in ("path", "event", "full_name"):
            for value in (None, "", "  ", 42):
                with self.subTest(field=field, value=value):
                    data = snapshot()
                    page = data["runs"]
                    newer = dict(page["workflow_runs"][0], run_number=6, id=42)
                    if field == "full_name":
                        newer["repository"] = dict(full_name=value)
                    else:
                        newer[field] = value
                    page["workflow_runs"].append(newer)
                    page["total_count"] = 2
                    result = self.invoke(data)
                    self.assertEqual(result.returncode, 2, result.stdout)
                    self.assertFalse(result.stdout)
                    self.assertNotIn("Traceback", result.stderr)

    def test_other_runs_do_not_shadow_matching_one(self):
        data = snapshot()
        page = data["runs"]
        run = page["workflow_runs"][0]
        page["workflow_runs"].extend([
            dict(run, run_number=6, id=42, head_sha=OLD),
            dict(run, run_number=7, id=43, event="push"),
            dict(run, run_number=8, id=44, path=".github/workflows/other.yml"),
            dict(run, run_number=9, id=45, repository=dict(full_name="other/project")),
        ])
        page["total_count"] = 5
        self.assertEqual(self.check(data, "passed")["run"], 41)

    def test_duplicate_observations_and_conflicts(self):
        data = snapshot()
        expected = self.check(data, "passed")
        for page, name in (("runs", "workflow_runs"), ("jobs", "jobs")):
            data = snapshot()
            items = data[page][name]
            items.append(dict(items[0]))
            self.assertEqual(self.check(data, "passed", "package"), expected)
            items[-1].update(conclusion="failure")
            self.check(data, "conflict")
            items[-1].update(id=99)
            data[page]["total_count"] += 1
            self.check(data, "conflict")

    def test_duplicate_numeric_types_conflict_in_either_order(self):
        for page, name, changes in (
            ("jobs", "jobs", dict(run_id=41.0)),
            ("runs", "workflow_runs", dict(run_number=5.0)),
            ("runs", "workflow_runs", dict(pull_requests=[dict(number=7.0)])),
        ):
            for first in (True, False):
                with self.subTest(changes=changes, first=first):
                    data = snapshot()
                    items = data[page][name]
                    items.insert(0 if first else 1, dict(items[0], **changes))
                    self.check(data, "conflict")

    def test_no_conflicting_or_unbound_job_credit(self):
        for changes in (dict(head_sha=OLD), dict(run_id=40), dict(conclusion="failure"),
                        dict(status="in_progress", conclusion=None), dict(status="queued"),
                        dict(conclusion="new_state")):
            with self.subTest(changes=changes):
                data = snapshot()
                data["jobs"]["jobs"][0].update(changes)
                self.check(data, "conflict")

    def test_unsuccessful_run_and_empty_or_truncated_pages(self):
        for result, status in [("failure", "failed"), ("timed_out", "failed"),
                               ("cancelled", "cancelled"), ("skipped", "skipped")]:
            data = snapshot()
            data["runs"]["workflow_runs"][0].update(conclusion=result)
            self.check(data, status)
        for page in ("runs", "jobs"):
            data = snapshot()
            data[page]["total_count"] += 1
            self.check(data, "missing")
        data = snapshot()
        data["runs"] = dict(total_count=0, workflow_runs=[])
        self.check(data, "missing")

    def test_cli_limits_and_invalid_input(self):
        cmd = [sys.executable, "-IB", SCRIPT]
        help_text = subprocess.check_output(cmd + ["--help"], text=True, timeout=5)
        self.assertIn("--require", help_text)
        cmd += ["--repo", REPO, "--pr", "7", "--workflow", WORKFLOW, "--event", "pull_request"]
        data = snapshot()
        data["jobs"]["jobs"][0]["run_attempt"] = True
        for extra, raw in [([], json.dumps(snapshot())), (["--require", "package"], json.dumps(data)),
                           (["--require", "package"], " " * (2**21 + 1)),
                           (["--require", "package"], '{"pr":0,"pr":1}'),
                           (["--require", "package"], "not JSON")]:
            proc = subprocess.run(cmd + ["--head", HEAD] + extra, input=raw, text=True,
                                  capture_output=True, timeout=5)
            self.assertEqual(proc.returncode, 2)
            self.assertFalse(proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
        proc = subprocess.run(cmd + ["--head", HEAD[:8], "--require", "package"],
                              input=json.dumps(snapshot()), text=True, capture_output=True, timeout=5)
        self.assertEqual(proc.returncode, 2)
