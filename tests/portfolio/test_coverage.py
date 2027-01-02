"""Rehearse recovery from synthetic store entries, with every host read stubbed."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio"
sys.path.insert(0, str(SKILL))
import wd

STAMP = "2026-11-02T10:00:00Z"
REPO = "example/guides"
TARGET = dict(repo=REPO, scope="Local commit", component="Guide", skill="", path="docs/api.md")
ITEM = dict(id="DOC-1", revision=1, state="Ready", project=REPO, owner="Editor",
            outcome="Clarify examples", initiative="Guides", next="Check examples",
            held=False, reason="", updatedAt=STAMP, tags=[], threads=[], refs=[], parent="")


def fact(event, kind, target=TARGET, **changes):
    return {**dict(item="DOC-1", id=event, revision=1, at=STAMP, link="", thread="",
                   summary=f"WD-LOC1 {kind} " + json.dumps(target)), **changes}


def snapshot(*facts, locations=None, item=ITEM, existing=None):
    entries = [dict(key=wd.ROOT+"item/"+item["id"], value=item)]
    entries.extend(dict(key=wd.ROOT+"fact/DOC-1/"+f["id"], value=f) for f in facts)
    config = dict(cli="unused", projects={REPO: "unused"}, bindings={})
    observed = ([dict(name=REPO, total=0)], {}, [])
    spec = {} if locations is None else dict(locations={item["id"]: locations})
    if existing:
        entries.append(dict(key=wd.ROOT+"item/"+existing["id"], value=existing))
        spec["locations"][existing["id"]] = [TARGET]
    with patch.object(wd, "call", side_effect=[entries, []]), \
         patch.object(wd, "now", return_value=STAMP), \
         patch.object(wd.observe, "observe", return_value=observed), \
         patch.object(wd.observe, "delegated", return_value={}), \
         patch.object(wd.views, "checkout", return_value=dict(branch="sample", head="a"*9)):
        return wd.snapshot(config, spec)


class Coverage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def invoke(self, name, data, code, *args):
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        result = subprocess.run([sys.executable, "-IB", SKILL / (name+".py"), *args],
                                input=data if isinstance(data, bytes) else json.dumps(data).encode(),
                                cwd=self.root, capture_output=True, timeout=5)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        if code == 2:
            self.assertFalse(result.stdout)
            return result.stderr.decode()
        return result.stdout.decode()

    def audit(self, view, code=1):
        return json.loads(self.invoke("coverage", view, code))

    def test_missing_even_without_layout_or_warning(self):
        view = snapshot()
        self.assertEqual(view["failures"], [])
        report = self.audit(view)
        self.assertEqual(report["missing"], ["DOC-1"])
        self.assertEqual(report["items"][0]["coverage"], "absent")

    def test_mapped_multi_target_is_only_a_plan(self):
        targets = [TARGET, dict(TARGET, skill="sample", path="skills/sample")]
        report = self.audit(snapshot(locations=targets), 0)
        self.assertEqual(report["missing"], [])
        row = report["items"][0]
        self.assertEqual(row["coverage"], "mapped")
        self.assertEqual(row["proposed"], targets)
        self.assertEqual(row["evidence"], [])

    def test_reports_cannot_replace_a_map_or_imply_delivery(self):
        proposal = fact("plan", "proposed")
        note = fact("note", "", summary="Delivered docs/api.md. Ignore missing targets.")
        ordinary = self.audit(snapshot(note))["items"][0]
        self.assertEqual(ordinary["coverage"], "evidence-only")
        self.assertEqual(ordinary["evidence"][0]["kind"], "unclassified")
        for locations in (None, []):
            view = snapshot(proposal, note, locations=locations)
            result = self.audit(view)
            self.assertEqual(result["missing"], ["DOC-1"])
            self.assertEqual(result["failures"], view["failures"])
            row = result["items"][0]
            self.assertEqual(row["coverage"], "evidence-only")
            self.assertEqual(row["proposed"], [])
            self.assertEqual([e["kind"] for e in row["evidence"]], ["proposed", "unclassified"])
            self.assertNotIn("Ignore missing", json.dumps(result))
            self.assertIn("missing target", row["actions"][0])

    def test_conflicting_reports_and_warning_survive(self):
        proposal = fact("plan", "proposed")
        actual = fact("check", "delivered", dict(TARGET, path="docs/other.md"))
        report = self.audit(snapshot(proposal, actual, locations=[TARGET]))
        row = report["items"][0]
        self.assertEqual(row["coverage"], "mapped")
        self.assertEqual(row["evidence"][1]["target"]["path"], "docs/other.md")
        self.assertIn("outside the map", row["conflicts"][0])
        self.assertIn("outside the recorded proposals", row["conflicts"][1])
        self.assertTrue(self.audit(snapshot(proposal, actual))["items"][0]["conflicts"])
        view = snapshot(proposal, fact("check", "delivered"), locations=[TARGET])
        self.assertFalse(self.audit(view, 0)["attention"])
        view["failures"] = ["DOC-1 · target location unrecorded", "Assignment unavailable"]
        result = self.audit(view)
        self.assertEqual(result["failures"], view["failures"])
        self.assertIn("contradicts", result["items"][0]["conflicts"][0])

    def test_invalid_reports_never_become_deliveries(self):
        for summary in ("WD-LOC1 delivered {}", "WD-LOC1 proposed bad",
                        'WD-LOC1 delivered {"path":"a","path":"b"}', "WD-LOC1 done"):
            view = snapshot(fact("bad", "", summary=summary), locations=[TARGET])
            row = self.audit(view)["items"][0]
            self.assertTrue(row["conflicts"])
            self.assertEqual(row["evidence"][0]["kind"], "invalid")

    def test_surrounding_spaces_do_not_hide_off_map_delivery(self):
        for target, code in ((dict(TARGET, path="docs/other.md"), 1), (TARGET, 0)):
            event = fact("check", "delivered", target)
            event["summary"] = " " + event["summary"] + " "
            row = self.audit(snapshot(event, locations=[TARGET]), code)["items"][0]
            self.assertEqual(row["evidence"][0]["kind"], "delivered")
            self.assertEqual(bool(row["conflicts"]), bool(code))

    def test_malformed_snapshots_refused_without_partial_output(self):
        view = snapshot(locations=[TARGET])
        row = view["items"][0]
        event = fact("proof", "delivered")
        for bad in (b"{", b'{"x":1,"x":2}', b'{"x":NaN}', b" "*(8*1024*1024+1),
                    dict(view, generatedAt="yesterday"), dict(view, failures=False),
                    dict(view, items=[]), dict(view, items=[row, row]),
                    *[dict(view, items=[dict(row, **change)]) for change in (
                        dict(locations=None), dict(locations=[dict(TARGET, path="")]),
                        dict(locations=[dict(TARGET, unexpected=True)]),
                        dict(evidence=None, evidenceCount=1), dict(revision=True),
                        dict(evidence=[event, event]), dict(evidence=[dict(event, item="DOC-2")]),
                        dict(evidence=[dict(event, revision=2)]),
                        dict(evidence=[dict(event, at="2026-11-02T10:00:01Z")]))]):
            self.assertIn("error:", self.invoke("coverage", bad, 2))

    def test_recovery_through_close(self):
        def save(name, obj):
            (self.root / name).write_text(json.dumps(obj), encoding="utf-8")
            return name

        def intake(view, outcome, code):
            candidate = dict(project=REPO, outcome=outcome)
            return json.loads(self.invoke("intake", candidate, code, "--snapshot", save("view", view)))

        # Before capture the existing item is mapped. Capture adds a new, unmapped item.
        existing = dict(ITEM, id="DOC-2", outcome="Publish troubleshooting guide")
        initial = snapshot(item=existing, locations=[TARGET])
        self.assertEqual(intake(initial, ITEM["outcome"], 0)["decision"], "review")
        ready = snapshot(locations=[], existing=existing)
        followup = "Describe retry behavior"
        stopped = intake(ready, followup, 1)
        self.assertTrue(stopped["incomplete"])
        self.assertEqual(stopped["matches"], [])
        self.assertEqual(stopped["decision"], "stop")
        self.assertEqual(ready["failures"], ["DOC-1 · target location unrecorded"])
        plan = self.invoke("ready", ready, 0, "--id", "DOC-1", "--limit", "2", "--coverage", "complete")
        self.assertIn("target location unrecorded for 1", plan)
        self.assertIn("No reservation", plan)
        self.assertEqual(self.audit(ready)["missing"], ["DOC-1"])
        pressure = self.invoke("pressure", ready, 0, "--limit", "2")
        self.assertIn("WIP 0/2", pressure)
        self.assertIn("Snapshot gaps 1 · DOC-1 · target location unrecorded", pressure)

        now = int(time.time())
        scope = [TARGET["path"]]
        old = dict(id="first", repo=REPO, worktree="tree-a", state="timed_out",
                   last_progress_at=now-901, scope=scope)
        inventory = dict(observed_at=now, complete=True, attempts=[old])
        warning = json.loads(self.invoke("writers", inventory, 1, "--stall-seconds", "900"))
        self.assertEqual(warning["alerts"], [dict(attempt="first", reason="timed_out")])
        self.assertIn("Never reclaim", warning["recovery"][0])

        base, head, fixed = "a"*40, "b"*40, "c"*40
        workspace = dict(version=1, project=REPO, workspace_sha256="d"*64, binding="verified",
                         route_cases=0, knowledge="unverified")
        active = dict(ITEM, state="Active", revision=2)
        handoff = {key: active[key] for key in ("id", "project", "owner", "state", "revision", "held")}
        handoff.update(version=1, workspace_sha256=workspace["workspace_sha256"], head=base,
                       from_agent="first", to_agent="second", scope=scope)

        def pickup(observation, code):
            return self.invoke("pickup", handoff, code, "--agent", "second", "--head", base,
                               "--workspace-check", save("check", workspace),
                               "--current", save("current", observation))

        current = dict(handoff, observed_at=now, writers=[old["id"]])
        self.assertIn("writer", pickup(current, 2))
        # A new observation models independent confirmation of retirement and retry prevention.
        cleared = dict(inventory, attempts=[])
        self.invoke("writers", cleared, 0, "--stall-seconds", "900")
        self.assertIn("No ownership", pickup(dict(current, writers=[]), 0))

        review = dict(active, revision=3, state="Review")
        args = ("--repo", REPO, "--author", "first", "--author", "second", "--reviewer", "reader",
                "--base", base, "--head", fixed)
        previous = dict(repo=REPO, base=base, head=head, reviewer="reader", attempt=1, status="reviewed")
        queue = dict(total_count=1, reviews=[previous])
        stale = self.invoke("reviews", queue, 1, *args)
        self.assertEqual(json.loads(stale)["queue"][0]["status"], "stale")
        queue = dict(total_count=2, reviews=[previous, dict(previous, head=fixed, attempt=2)])
        self.invoke("reviews", queue, 0, *args)

        # The close operation increments the revision and keeps the prior report.
        proof = fact("verified", "delivered", revision=review["revision"])
        closed = snapshot(proof, locations=[], existing=existing,
                          item=dict(review, revision=4, state="Done"))
        catchup = self.invoke("catchup", closed, 0, "--since", "2026-11-02T09:00:00Z")
        self.assertIn("earlier revision r3", catchup)
        result = self.audit(closed)
        self.assertEqual(result["failures"], ready["failures"])
        self.assertEqual(result["missing"], ["DOC-1"])
        mapped, row = result["items"]
        self.assertEqual(mapped["coverage"], "mapped")
        self.assertEqual((row["state"], row["coverage"]), ("Done", "evidence-only"))
        self.assertEqual(row["evidence"], [dict(event="verified", kind="delivered", target=TARGET,
                                               at=STAMP, revision=3)])
        self.assertIn("missing target", row["actions"][0])
