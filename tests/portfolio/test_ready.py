"""Offline planning checks against the actual roadmap projection of synthetic items."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

SKILL = Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio"
sys.path.insert(0, str(SKILL))
import views


def item(key, state="Ready", **changes):
    row = dict(id=key, revision=3, state=state, held=False, parent="", owner="Editor",
               project="Docs", threads=[], evidence=[])
    return {**row, **changes}


def snapshot(*items, after=None, **layout):
    data = dict(generatedAt="2026-12-01T17:01:00.000Z", items=list(items),
                projects=[dict(name="Docs", total=0)], failures=[], threadIndex=[], unlinked=[])
    views.apply_layout(data, dict(after=after or {}, **layout))
    return data


def run(data, *args, limit=2, coverage="complete"):
    command = [sys.executable, "-IB", SKILL / "ready.py", "--id", "D-1", "--limit", str(limit)]
    if coverage:
        command.extend(["--coverage", coverage])
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    return subprocess.run([*command, *args], input=raw, capture_output=True, timeout=5)


class Ready(unittest.TestCase):
    def refused(self, data, message, *args, **settings):
        result = run(data, *args, **settings)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse(result.stdout)
        self.assertIn(message, result.stderr.decode())
        self.assertNotIn(b"Traceback", result.stderr)

    def passes(self, data, *args, **settings):
        result = run(data, *args, **settings)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"D-1 r3", result.stdout)
        self.assertIn(b"No reservation or dispatch", result.stdout)
        return result.stdout.decode()

    def test_done_but_held_prerequisite_and_permitted_control(self):
        for held in (True, False):
            data = snapshot(item("D-1"), item("D-2", "Done", held=held),
                            after={"D-1": ["D-2"]})
            if held:
                self.refused(data, "D-2 is held")
            else:
                self.passes(data)

    def test_missing_cyclic_and_incomplete_prerequisites(self):
        self.refused(snapshot(item("D-1"), after={"D-1": ["D-2"]}), "Missing prerequisite D-2")
        data = snapshot(item("D-1"), item("D-2", "Done"), item("D-3", "Waiting"),
                        after={"D-1": ["D-2"], "D-2": ["D-3"]})
        self.refused(data, "D-3 is Waiting")
        data["roadmap"][0]["phases"][0]["tasks"][2]["after"] = ["D-1"]
        self.refused(data, "Cyclic")
        # The producer discards a cyclic layout and reports a gap.
        self.refused(snapshot(item("D-1"), after={"D-1": ["D-1"]}), "roadmap")

    def test_parent_chain_is_separate_from_done_prerequisites(self):
        def board(**fields):
            return snapshot(item("D-1", parent="D-2"), item("D-2", parent="D-3"),
                            item("D-3", **fields), after={"D-2": ["D-1"]})

        self.passes(board(state="Active"))
        self.refused(board(held=True), "D-3 is held")
        self.refused(board(state="Done"), "D-3 is closed")
        self.refused(board(parent="D-1"), "Cyclic parent")
        self.refused(board(parent="D-4"), "Missing parent D-4")

    def test_owner_and_item_blocks(self):
        data = snapshot(item("D-1", owner="Copy Editor"))
        self.passes(data, "--blocked-owner", "Designer")
        self.refused(data, "owner is blocked", "--blocked-owner", "Designer",
                     "--blocked-owner", "Copy Editor")
        self.refused(snapshot(item("D-1", held=True)), "D-1 is held")
        for state in ("Decision", "Inbox", "Waiting", "Parked", "Done"):
            self.refused(snapshot(item("D-1", state)), state)
        thread = dict(waitingForInput=True, settled=False)
        self.refused(snapshot(item("D-1", threads=[thread])), "owner input")

    def test_global_wip_counts_held_review_and_active_exactly_once(self):
        for state in ("Active", "Review"):
            other = item("D-2", "Review", held=True, project="Elsewhere")
            data = snapshot(item("D-1", state), other)
            self.assertIn("WIP 2/2", self.passes(data))
            self.refused(data, "WIP", limit=1)
            self.refused(snapshot(item("D-1"), item("D-3", state), other), "WIP")
        for limit in (0, 101):
            self.refused(snapshot(item("D-1")), "limit", limit=limit)

    def test_location_warnings_are_independent_of_coverage(self):
        data = snapshot(item("D-1"), locations={})
        self.assertIn("target location unrecorded", self.passes(data))
        for coverage in (None, "unknown"):
            self.refused(data, "coverage", coverage=coverage)
        for gap in ("D-1 · assignment unavailable · example@3", "Docs: partial thread list",
                    "D-1 · assignment steps unavailable · example@3 · target location unrecorded"):
            self.refused(dict(data, failures=data["failures"] + [gap]), "coverage")
        self.refused(dict(data, projects=[dict(name="Docs", unavailable=True)]), "coverage")
        self.refused(dict(data, projects=[]), "coverage")
        self.refused(dict(data, projects=[dict(name="Other", total=0)]), "coverage")

    def test_partial_project_listing_and_ambiguous_options(self):
        data = snapshot(item("D-1"))
        data["projects"][0]["total"] = 1
        self.refused(data, "coverage")
        data["threadIndex"] = [dict(project="Docs", id="example")]
        self.passes(data)
        for extra in (("--id", "D-1"), ("--limit", "3"), ("--coverage", "complete")):
            self.refused(data, "once", *extra)

    def test_malformed_input_cannot_suggest_readiness(self):
        data = snapshot(item("D-1"))
        for bad in (b"{", b"null", b" " * (8 * 1024 * 1024 + 1), b'{"x":1,"x":2}',
                    b'{"x":NaN}', snapshot(item("D-1", held=0)), snapshot(item("D-1", owner="")),
                    snapshot(item("D-1"), item("D-1")), snapshot(item("D-2")),
                    dict(data, roadmap=[]), dict(data, failures=None)):
            with self.subTest(kind=type(bad)):
                self.refused(bad, "error")
        for change in (dict(after=None), dict(parent="D-2"), dict(blockers=["D-2"])):
            data = snapshot(item("D-1"))
            data["roadmap"][0]["phases"][0]["tasks"][0].update(change)
            self.refused(data, "roadmap")

    def test_help(self):
        result = run(b"", "--help")
        self.assertEqual(result.returncode, 0)
        for example in (b"snapshot.json", b"--blocked-owner", b"--coverage", b"--limit"):
            self.assertIn(example, result.stdout)
