"""Offline diagnostics with fictional attempts and no host connections."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "skills/wd-portfolio/writers.py"


def attempt(name, *paths, **changes):
    return {**dict(id=name, worktree="tree-" + name, repo="sample/docs", scope=list(paths),
                   state="running", last_progress_at=int(time.time())), **changes}


def inventory(*attempts, **changes):
    return {**dict(observed_at=int(time.time()), complete=True, attempts=attempts), **changes}


class WritersCLI(unittest.TestCase):
    def invoke(self, data, *args):
        with tempfile.TemporaryDirectory() as root:
            result = subprocess.run(
                [sys.executable, "-IB", SCRIPT, *args],
                input=data if isinstance(data, bytes) else json.dumps(data).encode(),
                capture_output=True, cwd=root, timeout=5,
            )
            self.assertEqual(list(Path(root).iterdir()), [])
        self.assertNotIn(b"Traceback", result.stderr)
        return result

    def report(self, data, code):
        result = self.invoke(data, "--stall-seconds", "600")
        self.assertEqual(result.returncode, code, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "attention" if code else "no_findings")
        return report

    def test_conflicts_survive_different_worktrees_and_spelling(self):
        data = inventory(attempt("first", "unrelated", "Docs/API/index.md"),
                         attempt("second", "docs/api", repo="Sample/DOCS"),
                         attempt("third", "DOCS/API/INDEX.md"))
        report = self.report(data, 1)
        self.assertEqual(report["overlaps"], [
            dict(attempts=["first", "second"], path="docs/api"),
            dict(attempts=["first", "third"], path="docs/api/index.md"),
            dict(attempts=["second", "third"], path="docs/api"),
        ])
        self.assertIn("never reclaim", " ".join(report["recovery"]).lower())

    def test_disjoint_components_repositories_and_empty_inventory(self):
        data = inventory(attempt("one", "docs/api", "docs/api/manual"),
                         attempt("two", "docs/api2", worktree="tree-one"),
                         attempt("three", "docs/api", repo="sample/site"))
        for snapshot in (data, inventory()):
            report = self.report(snapshot, 0)
            self.assertEqual(report["overlaps"], [])
            self.assertEqual(report["recovery"], [])

    def test_canonical_order_before_case_folding(self):
        first = attempt("one", "docs/\u03b1\u0345\u0301")
        second = attempt("two", "docs/\u1fb4/index.md")
        report = self.report(inventory(first, second), 1)
        self.assertEqual(report["overlaps"], [dict(attempts=["one", "two"], path="docs/\u03ac\u03b9")])
        self.report(inventory(first, attempt("two", "docs/\u1fb4b/index.md")), 0)

    def test_paused_and_timed_out_still_overlap_with_retry(self):
        data = inventory(attempt("paused", "src", state="paused"),
                         attempt("old", "src/a", state="timed_out", last_progress_at=None),
                         attempt("retry", "src/a", state="queued"))
        report = self.report(data, 1)
        self.assertEqual(report["alerts"], [dict(attempt="paused", reason="paused"),
                                            dict(attempt="old", reason="timed_out")])
        self.assertEqual(len(report["overlaps"]), 3)
        self.assertEqual(report["gaps"], ["old lacks progress evidence"])
        self.assertEqual(len(report["recovery"]), 3)

    def test_stall_is_relative_to_observation_including_boundary(self):
        observed = int(time.time()) - 20
        data = inventory(attempt("recent", "a", last_progress_at=observed - 599),
                         attempt("stuck", "b", last_progress_at=observed - 600),
                         observed_at=observed)
        report = self.report(data, 1)
        self.assertEqual(report["alerts"], [dict(attempt="stuck", reason="stalled",
                                                  idle_seconds=600)])
        self.assertEqual(report["overlaps"], [])

    def test_coverage_gaps_preserve_known_overlaps(self):
        for snapshot in (inventory(complete=False), inventory(attempt("unknown")),
                         inventory(attempt("one", "file", last_progress_at=None))):
            self.assertTrue(self.report(snapshot, 1)["gaps"])
        for complete in (False, None, 1, "true"):
            data = inventory(attempt("one", "Café"), attempt("two", "Cafe\u0301/menu"),
                             attempt("unknown"), complete=complete)
            if complete is None:
                del data["complete"]
                del data["attempts"][2]["scope"]
            report = self.report(data, 1)
            self.assertEqual(report["gaps"], ["Writer coverage unconfirmed",
                                              "unknown has no known scope"])
            self.assertEqual(report["overlaps"], [dict(attempts=["one", "two"], path="café")])
        for stamp in (int(time.time()) - 301, int(time.time()) + 3600):
            self.assertIn("Stale or future inventory",
                          self.report(inventory(observed_at=stamp), 1)["gaps"])

    def test_documented_example_and_disjoint_timeout(self):
        example = SCRIPT.with_suffix(".md").read_text(encoding="utf-8").split("```json\n")[1]
        data = json.loads(example.split("```")[0])
        report = self.report(data, 1)
        self.assertEqual(report["overlaps"], [dict(attempts=["run-1", "run-2"], path="guide")])
        data["attempts"][1]["scope"] = ["guides/api.md"]
        data["observed_at"] = int(time.time())
        for row in data["attempts"]:
            row["last_progress_at"] = data["observed_at"]
        for state in ("paused", "timed_out"):
            data["attempts"][0]["state"] = state
            report = self.report(data, 1)
            self.assertEqual(report["overlaps"], [])
            self.assertEqual(report["alerts"], [dict(attempt="run-1", reason=state)])

    def test_invalid_inventory_fails_without_echo(self):
        good = attempt("one", "file")
        bad_rows = [dict(good, **change) for change in (
            dict(id=""), dict(repo="unknown"), dict(worktree=None), dict(state="PRIVATE"),
            dict(last_progress_at=True), dict(last_progress_at=int(time.time()) + 3600),
            dict(scope="file"), dict(scope=["file"] * 33), dict(extra="PRIVATE"),
        )]
        bad_rows.extend(dict(good, scope=[path]) for path in (
            "", "/root", "folder//name", "x/../y", "./a", "a\\b", "a/**", ".GIT/config",
            "x\nPRIVATE", "x ", None,
        ))
        cases = [inventory(row) for row in bad_rows]
        cases.extend([inventory(good, good), inventory(*[attempt(str(i), "a") for i in range(33)]),
                      {"observed_at": int(time.time()), "complete": True}, inventory(observed_at=True),
                      b'{"complete":false,"complete":true,"attempts":[],"observed_at":1}',
                      b" " * (256 * 1024) + b"{}", b"\xff", b"[" * 2000, b"null"])
        for data in cases:
            with self.subTest(data=str(data)[:120]):
                result = self.invoke(data, "--stall-seconds", "600")
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"PRIVATE", result.stderr)

    def test_help_and_threshold(self):
        result = self.invoke(b"", "--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn(b"--stall-seconds", result.stdout)
        for value in ("0", "-1", "none"):
            self.assertEqual(self.invoke(inventory(), "--stall-seconds", value).returncode, 2)

    def test_threshold_must_be_supplied_once(self):
        now = int(time.time())
        data = inventory(attempt("one", "docs", last_progress_at=now - 1200), observed_at=now)
        for threshold, code in (("900", 1), ("1800", 0)):
            result = self.invoke(data, "--stall-seconds", threshold)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertEqual(bool(json.loads(result.stdout)["alerts"]), code == 1)
        for first, second in (("900", "1800"), ("1800", "900"), ("900", "900")):
            with self.subTest(first=first, second=second):
                result = self.invoke(data, "--stall-seconds", first, "--stall-seconds", second)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
                self.assertIn(b"once", result.stderr)


if __name__ == "__main__":
    unittest.main()
