"""Run the read-only decision check against private, synthetic lesson packets."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "skills/wd-context/scripts/govern.py"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class GovernTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="lesson governance ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.packet = self.root / "packet.json"
        self.current = self.root / "current.json"
        self.decision = self.root / "decision.json"
        self.today = datetime.now(timezone.utc).date()
        self.expiry = str(self.today + timedelta(days=7))
        self.fields = dict(version=1, id="sample", audience="example-team",
                           source="example/toolkit", revision="a" * 40,
                           observed=str(self.today - timedelta(days=2)), expires=self.expiry,
                           scope="CLI review", lesson="Private synthetic text")
        self.packet.write_text(json.dumps(self.fields))
        self.current.write_text(json.dumps(dict(self.fields, revision="b" * 40)))
        self.review()

    def review(self, action="adopt", **changes):
        target = self.current if action == "retire" else self.packet
        record = dict(version=1, owner="example-owner", action=action,
                      packet_sha256=digest(target), expires=self.expiry)
        if action == "replace":
            record["predecessor_sha256"] = digest(self.current)
        self.decision.write_text(json.dumps({**record, **changes}))
        self.pin = digest(self.decision)

    def check(self, action="adopt", *, error=None, current=None, owner="example-owner"):
        if current is None:
            current = "none" if action == "adopt" else self.current
        command = [sys.executable, "-IBS", SCRIPT, action, "--owner", owner,
                   "--audience", "example-team", "--current", current,
                   "--decision", self.decision, "--reviewed-decision-sha256", self.pin]
        if action != "retire":
            command.extend(["--packet", self.packet])
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True,
                                timeout=5, stdin=subprocess.DEVNULL)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir()})
        self.assertNotIn(self.fields["lesson"], result.stdout + result.stderr)
        if error:
            self.assertEqual(result.returncode, 2, result)
            self.assertIn(error, result.stderr)
            self.assertFalse(result.stdout)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_adopt_only_the_exact_reviewed_bytes(self):
        self.assertEqual(self.check(), dict(status="eligible", action="adopt",
                                            packet_sha256=digest(self.packet),
                                            decision_sha256=self.pin))
        self.packet.write_bytes(self.packet.read_bytes() + b"\n")
        self.check(error="packet digest")
        self.review()
        self.decision.write_bytes(self.decision.read_bytes() + b"\n")
        self.check(error="decision digest")

    def test_decision_schema_owner_action_and_expiry(self):
        self.check(owner="other", error="owner")
        self.check("retire", error="action")
        self.check(current=self.current, error="--current")
        for changes, error in (
            (dict(version=True), "version"), (dict(version=1.0), "version"),
            (dict(version=2), "version"), (dict(lesson="extra"), "fields"),
            (dict(predecessor_sha256=digest(self.current)), "fields"),
            (dict(packet_sha256=None), "packet digest"),
            (dict(expires=str(self.today)), "expired decision"),
            (dict(expires=False), "YYYY-MM-DD"), (dict(expires="2027-02-30"), "YYYY-MM-DD"),
        ):
            with self.subTest(changes=changes):
                self.review(**changes)
                self.check(error=error)
        for data, error in ((b'{"owner":"one","owner":"two"}', "duplicate"),
                            (b"\xff", "UTF-8"), (b"[" * 2000, "UTF-8"),
                            (b"x" * 16385, "too large")):
            self.decision.write_bytes(data)
            self.pin = digest(self.decision)
            self.check(error=error)

    def test_replace_requires_exact_distinct_predecessor(self):
        self.review("replace")
        self.assertEqual(self.check("replace")["predecessor_sha256"], digest(self.current))
        self.check("replace", current="none", error="--current")
        self.current.write_bytes(self.current.read_bytes() + b" ")
        self.check("replace", error="predecessor digest")
        for changes, error in ((dict(id="other"), "lesson id"), (dict(audience="other"), "audience"),
                               (dict(), "unchanged")):
            self.current.write_text(json.dumps({**self.fields, **changes}, indent=2))
            self.review("replace")
            self.check("replace", error=error)

    def test_expired_current_may_be_replaced_or_retired_with_fresh_decision(self):
        self.current.write_text(json.dumps(dict(self.fields, expires=str(self.today))))
        self.review("replace")
        self.check("replace")
        self.review("retire")
        self.assertEqual(self.check("retire")["packet_sha256"], digest(self.current))
        self.check("retire", current=self.packet, error="packet digest")
        self.review("retire", expires=str(self.today))
        self.check("retire", error="expired decision")
        self.packet.write_bytes(self.current.read_bytes())
        for action in ("adopt", "replace"):
            self.review(action)
            self.check(action, error="expired lesson")

    def test_review_does_not_override_packet_validation(self):
        for changes, error in ((dict(audience="other"), "audience"),
                               (dict(owner="example-owner"), "fields"),
                               (dict(observed=self.fields["lesson"]), "YYYY-MM-DD"),
                               (dict(expires=self.fields["lesson"]), "YYYY-MM-DD"),
                               (dict(revision="main"), "revision")):
            self.packet.write_text(json.dumps({**self.fields, **changes}))
            self.review()
            self.check(error=error)

    def test_reject_relative_and_linked_evidence(self):
        self.review("retire")
        self.check("retire", current=self.current.name, error="absolute")
        linked = self.root / "linked.json"
        linked.symlink_to(self.current)
        self.check("retire", current=linked, error="cannot read")
