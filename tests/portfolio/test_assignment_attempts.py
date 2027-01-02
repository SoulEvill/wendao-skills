from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio"))
import wd


class AssignmentAttempts(unittest.TestCase):
    def setUp(self):
        self.item = dict(id="DOC-1", revision=3, state="Done", held=False, threads=[],
                         project="Docs", initiative="Examples", owner="Coordinator",
                         outcome="Checked examples", next="Accepted", parent="", tags=[], refs=[])
        self.entries = [dict(key=wd.ROOT+"item/DOC-1", value=self.item)]
        self.fact("assignment-retry")
        self.runs = {"first": dict(status="cancelled")}
        self.steps = {}
        self.threads = {}

    def fact(self, event, revision=2, item="DOC-1"):
        value = dict(item=item, id=event, revision=revision, at="2027-01-01",
                     summary="Checked", thread="", link="")
        self.entries.append(dict(key=wd.ROOT+"fact/"+item+"/"+event, value=value))

    def call(self, config, *args):
        prefix = "portfolio-receipt/v1/assignment/"
        if args == ("store", "list", wd.ROOT):
            return self.entries
        if args == ("store", "list", prefix):
            return [dict(key=prefix+run, value="DOC-1@2") for run in [*self.runs, "retry"]]
        self.assertEqual(args[0], "show")
        self.assertIn(args[1], self.runs, "An evidenced retry must not require run history")
        run = self.runs[args[1]]
        if isinstance(run, Exception):
            raise run
        return dict(run=run, steps=self.steps.get(args[1], []))

    def snapshot(self):
        with patch.object(wd, "call", self.call), \
             patch.object(wd.observe, "observe", return_value=([], self.threads, [])), \
             patch.object(wd.observe, "delegated", return_value={}):
            return wd.snapshot(dict(cli="unused", projects={}, bindings={}))

    def test_cancelled_attempt_survives_successful_retry_and_close(self):
        view = self.snapshot()
        gap = "DOC-1 · assignment without evidence · cancelled · first@2"
        self.assertEqual(view["failures"], [gap])
        self.assertEqual(view["items"][0]["state"], "Done")
        self.assertIn(gap, wd.summary(view))
        self.assertIn(gap, wd.views.repositories(view))
        self.assertIn(gap, wd.dashboard.render(view))
        self.fact("reconciled-first")
        resolved = self.snapshot()
        self.assertEqual(resolved["failures"], [])
        self.assertEqual(resolved["items"][0]["state"], "Done")

    def test_resolved_attempts_stay_quiet(self):
        self.fact("reconciled-first")
        for run in (dict(status="cancelled"), dict(status="failed"),
                    dict(status="completed", result={"ok": False})):
            with self.subTest(run=run):
                self.runs["first"] = run
                self.assertEqual(self.snapshot()["failures"], [])

    def test_only_original_item_revision_and_run_match(self):
        self.entries.append(dict(key=wd.ROOT+"item/DOC-2", value=dict(self.item, id="DOC-2")))
        for event in ("assignment-first", "reconciled-first"):
            self.fact(event, item="DOC-2")
            self.fact(event, revision=3)
        self.runs["other"] = dict(status="failed")
        self.fact("reconciled-other")
        self.assertEqual(self.snapshot()["failures"],
                         ["DOC-1 · assignment without evidence · cancelled · first@2"])
        self.runs["first"] = ValueError("history unavailable")
        self.assertEqual(self.snapshot()["failures"], ["DOC-1 · assignment unavailable · first@2"])

    def test_exact_reconciliation_survives_loss_and_return_of_history(self):
        self.fact("reconciled-first")
        self.runs["other"] = dict(status="failed")
        for history in (dict(status="cancelled"), ValueError("history unavailable"),
                        subprocess.TimeoutExpired("unused", 25), None, dict(status="cancelled")):
            with self.subTest(history=history):
                self.runs["first"] = history
                self.assertEqual(self.snapshot()["failures"],
                                 ["DOC-1 · assignment without evidence · failed · other@2"])

    def test_bad_steps_keep_valid_links_and_independent_failures(self):
        self.runs["other"] = dict(status="failed")
        self.threads["worker"] = dict(id="worker", settled=True)
        self.steps["other"] = [{}, {"threadId": None}]
        for bad in (None, "invalid", {"threadId": ["invalid"]}, {"threadId": 42}):
            with self.subTest(bad=bad):
                self.steps["first"] = [bad, {"threadId": "worker"}]
                view = self.snapshot()
                self.assertEqual(view["items"][0]["threads"], [self.threads["worker"]])
                self.assertCountEqual(view["failures"], [
                    "DOC-1 · assignment steps unavailable · first@2",
                    "DOC-1 · assignment without evidence · cancelled · first@2",
                    "DOC-1 · assignment without evidence · failed · other@2",
                ])

    def test_bad_steps_cannot_make_reconciliation_eligible(self):
        self.fact("reconciled-first")
        self.steps["first"] = None
        for status in ("running", "waiting", "completed"):
            with self.subTest(status=status):
                self.runs["first"] = dict(status=status, result={"ok": True})
                self.assertCountEqual(self.snapshot()["failures"], [
                    "DOC-1 · assignment steps unavailable · first@2",
                    f"DOC-1 · assignment without evidence · {status} · first@2",
                ])

    def test_unavailable_attempts_are_distinguishable_and_do_not_hide_other_gaps(self):
        self.runs = {"missing": ValueError("private detail"),
                     "unknown": KeyError("unknown run"),
                     "timeout": subprocess.TimeoutExpired("unused", 25),
                     "offline": OSError("private detail"),
                     "empty": None,
                     "first": dict(status="failed")}
        self.assertCountEqual(self.snapshot()["failures"], [
            "DOC-1 · assignment unavailable · missing@2",
            "DOC-1 · assignment unavailable · unknown@2",
            "DOC-1 · assignment unavailable · timeout@2",
            "DOC-1 · assignment unavailable · offline@2",
            "DOC-1 · assignment unavailable · empty@2",
            "DOC-1 · assignment without evidence · failed · first@2",
        ])

    def test_mismatched_run_cannot_validate_reconciliation(self):
        self.fact("reconciled-first")
        self.runs["first"] = dict(runId="other", status="failed")
        self.assertEqual(self.snapshot()["failures"], ["DOC-1 · assignment unavailable · first@2"])

    def test_reconciliation_cannot_replace_missing_success_evidence(self):
        self.runs["first"] = dict(status="completed", result={"ok": True})
        self.fact("reconciled-first")
        self.assertEqual(self.snapshot()["failures"],
                         ["DOC-1 · assignment without evidence · completed · first@2"])

    def test_in_flight_attempts_need_attention_only_after_close(self):
        for status in ("running", "waiting"):
            with self.subTest(status=status):
                self.runs["first"] = dict(status=status)
                self.item.update(state="Active", revision=2)
                self.assertEqual(self.snapshot()["failures"], [])
                self.item.update(state="Done", revision=3)
                self.assertEqual(self.snapshot()["failures"],
                                 [f"DOC-1 · assignment without evidence · {status} · first@2"])
