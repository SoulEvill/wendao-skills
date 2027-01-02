"""Synthetic review histories, independent of any host or provider."""
import json
from pathlib import Path
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / "skills/wd-portfolio/reviews.py"
REPO = "example/project"
BASE, HEAD, FIX = ("a" * 40, "b" * 40, "c" * 40)


def review(**changes):
    row = dict(repo=REPO, base=BASE, head=HEAD, reviewer="reader", attempt=1, status="reviewed")
    row.update(changes)
    return row


class ReviewTests(unittest.TestCase):
    def invoke(self, *rows, head=HEAD, base=BASE, extra=(), raw=None):
        args = [sys.executable, "-IB", SCRIPT, "--repo", REPO, "--base", base,
                "--head", head, "--author", "writer", "--reviewer", "reader", *extra]
        if raw is None:
            raw = json.dumps(dict(total_count=len(rows), reviews=rows))
        return subprocess.run(args, input=raw, text=True, capture_output=True, timeout=5)

    def check(self, status, *rows, **kwargs):
        result = self.invoke(*rows, **kwargs)
        self.assertEqual(result.returncode, 0 if status == "reviewed" else 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["queue"][0]["status"], status)
        return report

    def invalid(self, *rows, **kwargs):
        result = self.invoke(*rows, **kwargs)
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertFalse(result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr

    def test_fix_needs_its_own_review(self):
        old = review()
        report = self.check("stale", old, head=FIX)
        self.assertEqual(report["head"], FIX)
        self.check("stale", old, base=FIX)
        self.check("reviewed", old, review(attempt=2, head=FIX), head=FIX)

    def test_failed_attempt_cannot_reuse_earlier_review(self):
        for status in ("failed", "pending", "cancelled", "changes_requested"):
            with self.subTest(status=status):
                retry = review(attempt=2, status=status)
                self.check(status, retry, review())
                stale = self.check("stale", review(), retry, head=FIX)["queue"][0]
                self.assertEqual((stale["observed_status"], stale["observed_head"]), (status, HEAD))
                self.check("reviewed", review(attempt=3, head=FIX), retry, review(), head=FIX)
        self.check("reviewed", review())

    def test_newer_mismatch_cannot_resurrect_older_match(self):
        entry = self.check("stale", review(attempt=2, base=FIX), review())["queue"][0]
        self.assertEqual((entry["attempt"], entry["observed_base"]), (2, FIX))

    def test_each_review_history_starts_at_one_and_has_no_gaps(self):
        self.check("reviewed", review(attempt=2), review(status="failed"))
        self.invalid(review(attempt=2))
        self.invalid(review(), review(attempt=3))
        self.invalid(review(attempt=2**53 - 1))
        self.invalid(review(), review(reviewer="second", attempt=2), extra=("--reviewer", "second"))

    def test_roster_and_order_are_independent_of_evidence(self):
        self.check("missing")
        extra = ("--author", "cowriter", "--reviewer", "second")
        result = self.invoke(review(), extra=extra)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)["queue"][1],
                         {"reviewer": "second", "status": "missing"})
        report = self.check("reviewed", review(reviewer="SECOND"), review(), extra=extra)
        self.assertEqual([row["reviewer"] for row in report["queue"]], ["reader", "second"])

    def test_self_review_aliases_and_foreign_evidence(self):
        for extra in (("--author", "Reader"), ("--reviewer", "WRITER")):
            self.assertIn("authors cannot", self.invalid(review(), extra=extra))
        self.invalid(review(), extra=("--reviewer", "Reader"))
        for name in ("writer", "other", "reader ", "", None):
            self.invalid(review(reviewer=name))
        self.invalid(review(repo="other/project"))

    def test_full_pins_only(self):
        for pin in ("0" * 40, HEAD[:12], HEAD.upper(), BASE, "d" * 64):
            self.invalid(review(), head=pin)
            self.invalid(review(head=pin))
        self.check("reviewed", review(base="b" * 64, head="d" * 64),
                   base="b" * 64, head="d" * 64)

    def test_ambiguous_candidate(self):
        self.invalid(review(), head=FIX, extra=("--head", HEAD))
        self.invalid(review(), base=FIX, extra=("--base", BASE))
        self.invalid(review(repo="other/project"), extra=("--repo", "other/project"))

    def test_invalid_attempts_and_conflicts(self):
        for attempt in (True, 1.0, "1", 0, -1, 2**53):
            self.invalid(review(attempt=attempt))
        self.invalid(review(), review(status="failed"))
        self.invalid(review(), review(reviewer="READER", head=FIX))
        self.invalid(review(status="approved"))
        self.invalid(review(notes="writer context"))
        partial = review()
        del partial["base"]
        self.invalid(review(), partial)

    def test_help_and_snapshot_limits(self):
        help_text = subprocess.check_output([sys.executable, "-IB", SCRIPT, "--help"],
                                            text=True, timeout=5)
        self.assertIn("--reviewer", help_text)
        for raw in ('{"total_count":0,"reviews":[],"reviews":[]}', "not JSON",
                    '{"total_count":false,"reviews":[]}', '{"total_count":1,"reviews":[]}',
                    " " * (256 * 1024 + 1)):
            self.invalid(raw=raw)
        self.invalid(*(review(attempt=i+1) for i in range(513)))
