"""Synthetic T3 list responses only. No server or user profile required."""

import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio"))
import observe


def thread(key, status="completed", **extra):
    return dict(
        threadId=key, link=f"t3://thread/{key}", status=status,
        settled=False, waitingForInput=False,
    ) | extra


FAKE = """#!/usr/bin/env python3
from pathlib import Path
import sys
args = sys.argv[1:]
assert args == ["thread", "list", "--project", args[3], "--json"]
root = Path(args[3])
if root.name == "timeout":
    import time
    time.sleep(20)
if not root.is_dir():
    sys.exit("PRIVATE DIAGNOSTIC")
sys.stdout.buffer.write((root / "reply").read_bytes())
"""


class ObserveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="portfolio test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cli = self.root / "fake t3"
        self.cli.write_text(FAKE)
        self.cli.chmod(0o700)

    def project(self, name, reply):
        path = self.root / name
        path.mkdir()
        if not isinstance(reply, bytes):
            reply = json.dumps(reply).encode()
        (path / "reply").write_bytes(reply)
        return path

    def test_counts_projection_and_order(self):
        rows = [
            thread("a", "running", group={"name": "<team>", "icon": "PRIVATE"},
                   parentThreadId="p", openPullRequestCount=2, project="unlisted",
                   title="PRIVATE", messages=["PRIVATE"]),
            thread("b", "failed", settled=True),
            thread("c", "failed"),
            thread("d", "waiting", waitingForInput=True),
            thread("e", "queued"),
            thread("f", group=None, parentThreadId=None, openPullRequestCount=None),
        ]
        projects = {
            "Z": self.project("one ; echo test", {"threads": rows, "total": 6, "nextCursor": None}),
            "A": str(self.project("two", [])),
        }
        summaries, threads, gaps = observe.observe(self.cli, projects)
        self.assertEqual(gaps, [])
        self.assertEqual(summaries, [
            dict(name="Z", total=6, settled=1, snoozed=0, open=5, active=2, failed=1, needsOwner=1),
            dict(name="A", total=0, settled=0, snoozed=0, open=0, active=0, failed=0, needsOwner=0),
        ])
        self.assertEqual(threads["a"], dict(
            id="a", link="t3://thread/a", status="running", settled=False,
            waitingForInput=False, project="Z", group="<team>", parentThreadId="p",
            openPullRequestCount=2, snoozed=False, pinned=False,
            blockedOnThreadWait=False, pendingBackgroundTasks=0,
        ))
        self.assertEqual(threads["f"]["group"], "")
        self.assertEqual(threads["f"]["parentThreadId"], "")
        self.assertEqual(threads["f"]["openPullRequestCount"], 0)
        self.assertNotIn("PRIVATE", str(threads))

    def test_unsettled_signals_overlap_across_open_and_snoozed(self):
        rows = [
            thread("old", "failed", settled=True, snoozed=True, waitingForInput=True,
                   pendingBackgroundTasks=1),
            thread("later", "failed", snoozed=True, waitingForInput=True),
            thread("background", "idle", snoozed=True, pendingBackgroundTasks=["PRIVATE"]),
            thread("awake", "idle", pinned=True, blockedOnThreadWait=True),
            thread("finished", pendingBackgroundTasks=[]),
            thread("busy", pendingBackgroundTasks=3.0),
            thread("running", "running", pendingBackgroundTasks=2),
        ]
        summaries, threads, gaps = observe.observe(self.cli, {"one": self.project("one", rows)})
        self.assertEqual(gaps, [])
        self.assertEqual(summaries, [
            dict(name="one", total=7, settled=1, snoozed=2, open=4, active=3, failed=1, needsOwner=1)
        ])
        self.assertIs(threads["old"]["snoozed"], True)
        self.assertIs(threads["awake"]["pinned"], True)
        self.assertIs(threads["awake"]["blockedOnThreadWait"], True)
        self.assertEqual(threads["background"]["pendingBackgroundTasks"], 1)
        self.assertEqual(threads["finished"]["pendingBackgroundTasks"], 0)
        self.assertEqual(threads["busy"]["pendingBackgroundTasks"], 3)
        self.assertIs(type(threads["busy"]["pendingBackgroundTasks"]), int)
        self.assertNotIn("PRIVATE", str(threads))

    def test_bound_rows_require_their_own_matching_project_id(self):
        rows = [thread("missing"), thread("foreign", projectId="other"), thread("ok", projectId="p")]
        projects = {
            "one": self.project("one", dict(projectId="p", threads=rows)),
            "two": self.project("two", [thread("wrong", projectId="p"), thread("valid", projectId="q")]),
        }
        summaries, threads, gaps = observe.observe(self.cli, projects, bindings={"one": "p", "two": "q"})
        self.assertEqual(list(threads), ["ok", "valid"])
        self.assertEqual([s["total"] for s in summaries], [1, 1])
        self.assertTrue(all(s.get("unavailable") for s in summaries))
        self.assertEqual(len(gaps), 3)
        _, unbound, _ = observe.observe(self.cli, projects)
        self.assertEqual(set(unbound), {"missing", "ok", "wrong", "valid"})

    def test_missing_binding_and_conflicting_list_are_gaps(self):
        projects = {
            "one": self.project("one", [thread("missing")]),
            "two": self.project("two", dict(projectId="other", threads=[])),
        }
        summaries, threads, gaps = observe.observe(self.cli, projects, bindings={"two": "q"})
        self.assertEqual((summaries, threads), ([], {}))
        self.assertEqual(len(gaps), 2)

    def test_duplicate_ids_excluded_everywhere(self):
        projects = {
            "one": self.project("one", [thread("cross"), thread("same"), thread("same")]),
            "two": self.project("two", [thread("cross"), thread("unique")]),
        }
        summaries, threads, gaps = observe.observe(self.cli, projects)
        self.assertEqual(list(threads), ["unique"])
        self.assertEqual([s["total"] for s in summaries], [0, 1])
        self.assertTrue(all(s.get("unavailable") for s in summaries))
        for name in projects:
            self.assertTrue(any(name in g and "duplicate" in g for g in gaps))

    def test_partial_page_invalid_and_foreign_rows(self):
        rows = [
            None, {}, thread(" "), thread("s", settled="false"),
            thread("w", waitingForInput=0), thread("bad", ["failed"]),
            thread("unknown", "made-up"), thread("l", link=None),
            thread("pr", openPullRequestCount=True), thread("g", group={"name": 2}),
            thread("snooze", snoozed="false"), thread("pin", pinned=1),
            thread("blocked", blockedOnThreadWait=[]), thread("negative", pendingBackgroundTasks=-1),
            thread("bool", pendingBackgroundTasks=True), thread("fraction", pendingBackgroundTasks=1.5),
            thread("p", parentThreadId=[]), thread("foreign", projectId="other"),
            thread("wrong-path", projectPath="/not-listed"),
            thread("stale", movedTo={"threadId": "new"}), thread("ok", projectId="here"),
        ]
        projects = {
            "one": self.project("one", dict(threads=rows, projectId="here", nextCursor=2)),
            "two": self.project("two", dict(threads=[], total=1)),
        }
        summaries, threads, gaps = observe.observe(self.cli, projects)
        self.assertEqual(list(threads), ["ok"])
        self.assertEqual([s["total"] for s in summaries], [1, 0])
        self.assertTrue(all(s.get("unavailable") for s in summaries))
        self.assertEqual(len(gaps), len(rows) - 1 + 2)
        for name in projects:
            self.assertTrue(any(name in g and "partial" in g for g in gaps))

    def test_unavailable_is_not_empty_and_diagnostics_do_not_escape(self):
        projects = {
            "missing": self.root / "absent",
            "relative": "relative",
            "broken": self.project("broken", b"PRIVATE invalid JSON"),
            "encoding": self.project("encoding", b"\xff"),
            "shape": self.project("shape", {"threads": {}}),
            "foreign": self.project("foreign", dict(projectPath="/not-listed", threads=[])),
            "ok": self.project("ok", [thread("ok")]),
        }
        summaries, threads, gaps = observe.observe(self.cli, projects)
        self.assertEqual([s["name"] for s in summaries], ["ok"])
        self.assertEqual(list(threads), ["ok"])
        self.assertEqual(len(gaps), len(projects) - 1)
        self.assertNotIn("PRIVATE", str(gaps))
        self.assertNotIn(str(self.root), str(gaps))

    def test_timeout_and_missing_executable(self):
        projects = {"slow": self.project("timeout", [])}
        with patch.object(observe, "_TIMEOUT", 0.2):
            summaries, threads, gaps = observe.observe(self.cli, projects)
        self.assertEqual((summaries, threads), ([], {}))
        self.assertIn("timed out", gaps[0])
        self.assertTrue(observe.observe(self.root / "missing", projects)[2])
        self.assertTrue(observe.observe(None, projects)[2])

    def test_only_configured_projects_in_bounded_parallel_batches(self):
        self.assertEqual(observe.observe(self.cli, {}), ([], {}, []))
        workers = observe._WORKERS
        self.assertTrue(1 < workers <= 8)
        barrier = threading.Barrier(workers, timeout=5)
        seen_workers = set()
        projects = {str(i): str(self.root / str(i)) for i in range(workers * 2)}

        def run(args, **kwargs):
            self.assertIn(args[4], projects.values())
            self.assertEqual(args, [self.cli, "thread", "list", "--project", args[4], "--json"])
            self.assertIs(kwargs["stderr"], subprocess.DEVNULL)
            self.assertIs(kwargs["stdin"], subprocess.DEVNULL)
            self.assertGreater(kwargs["timeout"], 0)
            seen_workers.add(threading.get_ident())
            barrier.wait()
            return subprocess.CompletedProcess(args, 0, b"[]")

        with patch.object(subprocess, "run", side_effect=run) as listing:
            summaries, _, gaps = observe.observe(self.cli, projects)
        self.assertEqual(gaps, [])
        self.assertEqual(listing.call_count, len(projects))
        self.assertEqual(len(seen_workers), workers)
        self.assertEqual([s["name"] for s in summaries], list(projects))
