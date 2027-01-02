"""Exercise the offline pressure report with synthetic wd.py snapshots."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio" / "pressure.py"
STAMP = "2026-12-01T17:01:00Z"


def thread(key, status="idle", **fields):
    return {**dict(id=key, project="Docs", status=status, settled=False,
                   waitingForInput=False, pendingBackgroundTasks=0), **fields}


def item(key, state, *threads, held=False, project="Docs"):
    return dict(id=key, project=project, state=state, held=held, threads=list(threads))


def snapshot(index, *items):
    return dict(generatedAt=STAMP, items=list(items), threadIndex=index,
                projects=[dict(name="Docs", total=len(index))], unlinked=[], failures=[])


def twenty():
    coordinator = thread("coordinator", "running", waitingForInput=True)
    index = [coordinator] + [thread(f"reader-{i}") for i in range(19)]
    return snapshot(index, item("DOC-1", "Active", coordinator, held=True),
                    item("ART-2", "Parked", coordinator, held=True),
                    item("WEB-3", "Decision", coordinator, held=True),
                    item("WEB-4", "Decision"), item("DOC-5", "Review"))


def fifty():
    index = [thread(f"agent-{i}", "running") for i in range(25)]
    index += [thread(f"reader-{i}", "completed") for i in range(19)]
    index += [thread("queued", "queued"), thread("background", pendingBackgroundTasks=2),
              thread("failed", "failed", waitingForInput=True),
              thread("input", "waiting", waitingForInput=True),
              thread("settled", "failed", settled=True, waitingForInput=True)]
    delegate = thread("workflow:delegate", "starting")
    data = snapshot(index, item("DOC-1", "Review", delegate, held=True),
                    item("DOC-2", "Waiting"), item("DOC-3", "Ready"),
                    *(item(f"ART-{i}", "Decision") for i in range(1, 13)))
    data["threadIndex"].append(index[0])
    data["unlinked"] = [index[0], index[-3], index[-2]]
    return data


def run(data, *args):
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    return subprocess.run([sys.executable, "-IB", SCRIPT, *args], input=raw,
                          capture_output=True, timeout=5)


class Pressure(unittest.TestCase):
    def report(self, data, *args):
        result = run(data, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.decode()

    def test_twenty_shared_coordinator_is_one_attention_signal(self):
        data = twenty()
        out = self.report(data, "--limit", "2")
        for label in (STAMP, "Decision backlog 1 · WEB-4", "Held decisions 1 · WEB-3",
                      "Holds 3 · ART-2, DOC-1, WEB-3", "WIP 2/2 · Active 1 · Review 1 · held 1",
                      "Threads observed 20 · busy 1", "awaiting input 1", "failed 0",
                      "Links do not prove dispatch or execution"):
            self.assertIn(label, out)
        # No attribution of the coordinator's activity to any of the three outcomes.
        for row in data["items"]:
            row["threads"] = []
        self.assertEqual(self.report(data, "--limit", "2"), out)

    def test_idle_control_and_independent_capacity(self):
        data = snapshot([thread("idle")], item("DOC-1", "Active"))
        out = self.report(data)
        self.assertIn("WIP 1 · limit unknown", out)
        self.assertIn("Threads observed 1 · busy 0", out)
        self.assertIn("Decision backlog 0", out)
        self.assertIn("Holds 0", out)
        self.assertIn("WIP 2/1", self.report(twenty(), "--limit", "1"))

    def test_fifty_including_delegate_and_repeated_index_and_alerts(self):
        data = fifty()
        out = self.report(data, "--limit", "4")
        for label in ("Decision backlog 12", "Holds 1 · DOC-1", "WIP 1/4",
                      "Threads observed 50 · busy 28 · awaiting input 2 · failed 1",
                      "running 25", "Snapshot gaps 0", "+7 more"):
            self.assertIn(label, out)
        data["threadIndex"].reverse()
        data["items"].reverse()
        self.assertEqual(self.report(data, "--limit", "4"), out)
        self.assertLess(len(out), 800)

    def test_only_workflow_delegates_can_be_outside_the_index_without_a_gap(self):
        delegate = thread("workflow:reader", "preparing", pendingBackgroundTasks=3)
        data = snapshot([], item("DOC-1", "Waiting", delegate), item("DOC-2", "Ready", delegate))
        out = self.report(data)
        self.assertIn("Threads observed 1 · busy 1", out)
        self.assertIn("running 0", out)
        self.assertIn("Snapshot gaps 0", out)
        delegate["id"] = "reader"
        self.assertIn("outside the project index", self.report(data))
        delegate.update(id="workflow:reader", project="Missing")
        self.assertIn("Missing project coverage", self.report(data))

    def test_unavailable_and_partial_coverage_differ_from_empty(self):
        data = snapshot([], item("DOC-1", "Decision"))
        self.assertIn("Threads observed 0 · busy 0", self.report(data))
        data["projects"] = [dict(name="Docs", unavailable=True)]
        data["failures"] = ["DOC-1 has unavailable thread links"]
        out = self.report(data)
        for label in ("Decision backlog 1", "Thread activity unknown", "Docs",
                      "Snapshot gaps 2", "DOC-1 has unavailable thread links"):
            self.assertIn(label, out)
        self.assertNotIn("busy 0", out)
        for changes in (dict(projects=[]), dict(projects=[dict(name="Docs", total=21)]),
                        dict(failures=["Partial assignment history"])):
            out = self.report(dict(twenty(), **changes))
            self.assertIn("partial", out)
            self.assertIn("busy 1", out)
            self.assertIn("Snapshot gaps 1", out)

    def test_item_project_absent_from_observed_projects(self):
        active = item("DOC-1", "Active", project="Guides")
        data = snapshot([], active)
        unknown = self.report(data)
        self.assertIn("Thread activity unknown", unknown)
        self.assertIn("Snapshot gaps 1", unknown)
        self.assertNotIn("busy 0", unknown)
        self.assertIn("partial, totals unknown", self.report(snapshot([thread("reader")], active)))
        data["projects"].append(dict(name="Guides", total=0))
        complete = self.report(data)
        self.assertIn("Threads observed 0 · busy 0", complete)
        self.assertIn("Snapshot gaps 0", complete)
        del active["project"]
        self.refused(data)

    def test_conflicting_or_invalid_records_never_produce_counts(self):
        data = twenty()
        first = data["threadIndex"][0]
        for changes in (dict(status="idle"), dict(waitingForInput=False), dict(project="Art"),
                        dict(pendingBackgroundTasks=True), dict(settled=0), dict(id=""),
                        dict(status="unknown"), dict(waitingForInput=None)):
            self.refused(dict(data, unlinked=[dict(first, **changes)]))
        for changes in (dict(held=1), dict(state="Approved"), dict(id="DOC-1\n"), dict(threads=None)):
            self.refused(dict(data, items=[dict(data["items"][0], **changes)]))
        self.refused(dict(data, items=data["items"] * 2))
        self.refused(dict(data, projects=data["projects"] * 2))

    def refused(self, data, *args):
        result = run(data, *args)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(result.stdout)
        self.assertIn(b"error:", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)

    def test_bounded_strict_snapshot_and_options(self):
        for bad in (b"{", b"null", b'{"x":0,"x":1}', b'{"x":NaN}', b"\xff",
                    b" " * (8 * 1024 * 1024 + 1), dict(twenty(), generatedAt="yesterday"),
                    dict(twenty(), failures=["gap\nspoof"]), dict(twenty(), failures=None),
                    dict(twenty(), threadIndex=None), dict(twenty(), items=[])):
            self.refused(bad)
        for args in (("--limit", "0"), ("--limit", "101"), ("--limit", "2", "--limit", "3")):
            self.refused(twenty(), *args)
        self.assertIn("snapshot.json", self.report(b"", "--help"))
