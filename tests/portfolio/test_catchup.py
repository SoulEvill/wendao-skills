"""Exercise the offline reader with synthetic snapshots and no host profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio" / "catchup.py"
SINCE = "2026-12-01T09:00:00-08:00"
BOUNDARY = "2026-12-01T17:00:00Z"
END = "2026-12-01T17:01:00Z"


def item(key, **fields):
    row = dict(id=key, revision=3, state="Active", updatedAt=BOUNDARY, held=False,
               reason="", owner="Editor", project="Docs", outcome="Improve examples",
               next="Check both clients", evidence=[])
    return {**row, **fields}


def fact(event, at):
    return dict(id=event, at=at, item="DOC-1", revision=2, summary="Checked examples",
                thread="", link="")


def snapshot(*items):
    return dict(generatedAt=END, items=list(items), failures=[])


def run(data, *args):
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    return subprocess.run([sys.executable, "-IB", SCRIPT, *args], input=raw,
                          capture_output=True, timeout=5)


class Catchup(unittest.TestCase):
    def report(self, data, since=SINCE):
        result = run(data, "--since", since)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.decode()

    def test_open_checkpoint_closed_snapshot_and_late_evidence(self):
        data = snapshot(item("DOC-1", evidence=[fact("baseline", BOUNDARY), fact("late-check", END)]),
                        item("DOC-2"), item("DOC-3", updatedAt="2026-12-01T17:00:00.001Z"))
        out = self.report(data)
        self.assertIn("DOC-1 r3", out)
        self.assertIn("Evidence only", out)
        self.assertIn("late-check", out)
        self.assertIn("earlier revision r2", out)
        self.assertNotIn("baseline", out)
        self.assertNotIn("DOC-2", out)
        self.assertIn("DOC-3 r3", out)
        self.assertIn("Check both clients", out)
        self.assertNotIn("DOC-", self.report(data, END))

    def test_explicit_aware_checkpoint_required(self):
        for args in [(), ("--since", "2026-12-01T17:00:00"), ("--since", "yesterday"),
                     ("--since", BOUNDARY, "--since", END), ("--since", "2026-12-01T09:00:00-07:60"),
                     ("--since", "2026-12-01T17:01:01Z")]:
            with self.subTest(args=args):
                result = run(snapshot(item("DOC-1")), *args)
                self.assertEqual(result.returncode, 2)
                self.assertIn(b"--since", result.stderr)
                self.assertFalse(result.stdout)

    def test_current_attention_survives_an_empty_window(self):
        data = snapshot(item("DOC-1", state="Decision", held=True, reason="Await owner"),
                        item("DOC-2", state="Waiting"), item("DOC-3", state="Ready"),
                        item("DOC-4", state="Parked"))
        data["roadmap"] = [{"phases": [{"tasks": [
            {"id": row["id"], "blockers": ["DOC-2"] if row["id"] == "DOC-3" else []}
            for row in data["items"]]}]}]
        data["failures"] = ["Docs unavailable"]
        out = self.report(data, END)
        for expected in ("Decision", "HOLD", "Await owner", "DOC-2 r3", "Waiting",
                         "DOC-3 r3", "Blocked by DOC-2", "GAP · Docs unavailable",
                         "Incomplete history", "No changes visible", "No acknowledgment"):
            self.assertIn(expected, out)
        self.assertNotIn("DOC-4", out)

    def test_old_evidence_is_not_new_when_item_changes(self):
        data = snapshot(item("DOC-1", updatedAt=END, state="Done",
                             evidence=[fact("old-event", "2026-12-01T16:59:00Z")]))
        out = self.report(data)
        self.assertIn("Done", out)
        self.assertIn(END, out)
        self.assertIn(SINCE, out)
        self.assertNotIn("old-event", out)
        self.assertNotIn("Checked examples", out)

    def test_bounded_strict_json(self):
        data = json.dumps(snapshot(item("DOC-1"))).encode()
        for raw in [data + b" " * (8 * 1024 * 1024),
                    b'{"items": [], ' + data[1:], b'{"extra": NaN, ' + data[1:]]:
            result = run(raw, "--since", SINCE)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)

    def test_malformed_snapshots_fail_before_any_report(self):
        row = item("DOC-1", updatedAt=END)
        event = fact("seen", END)
        for bad in [b"{", b'{"items": [], "items": []}', b"null", snapshot(), [row],
                    dict(snapshot(row), generatedAt="2026-12-01"), snapshot(row, row),
                    snapshot(dict(row, held="false")), snapshot(dict(row, revision=True)),
                    snapshot(dict(row, next="OK\nHOLD")), snapshot(dict(row, updatedAt="bad")),
                    snapshot(dict(row, updatedAt="2026-12-01T17:01:00.001Z")),
                    snapshot(dict(row, evidenceCount=2, evidence=None)),
                    snapshot(dict(row, evidence=[event, event])),
                    snapshot(dict(row, evidence=[dict(event, revision=4)])),
                    snapshot(dict(row, evidence=[dict(event, item="DOC-2")])),
                    snapshot(dict(row, evidence=[dict(event, at="2026-12-01T17:00:01")])),
                    snapshot(dict(row, evidence=[dict(event, at="2026-12-02T00:00:00Z")])),
                    dict(snapshot(row), failures="missing"), dict(snapshot(row), roadmap=[{}])]:
            with self.subTest(bad=bad):
                result = run(bad, "--since", SINCE)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
                self.assertIn(b"error:", result.stderr)
                self.assertNotIn(b"Traceback", result.stderr)

    def test_utf8_output_with_ascii_stdio(self):
        data = snapshot(item("DOC-1", updatedAt=END, outcome="Résumé 完成"))
        expected = self.report(data)
        self.assertIn("Résumé 完成", expected)
        result = subprocess.run(
            [sys.executable, "-BPS", SCRIPT, "--since", SINCE],
            env=dict(os.environ, PYTHONIOENCODING="ascii"),
            input=json.dumps(data).encode(), capture_output=True, timeout=5,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.decode("utf-8"), expected)

    def test_help_and_repeatable_read_only_input(self):
        help_text = run(b"", "--help")
        self.assertEqual(help_text.returncode, 0)
        self.assertIn(b"--since", help_text.stdout)
        event = dict(fact("example", END), summary="Read café", revision=3)
        data = snapshot(item("DOC-1", evidence=[event]))
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "snapshot.json"
            original = json.dumps(data).encode()
            source.write_bytes(original)

            def read():
                with source.open("rb") as stream:
                    return subprocess.check_output([sys.executable, "-IB", SCRIPT, "--since", SINCE],
                                                   cwd=temp, stdin=stream, timeout=5)

            output = read()
            self.assertIn("Read café", output.decode())
            self.assertNotIn(b"earlier revision", output)
            self.assertEqual(read(), output)
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(list(Path(temp).iterdir()), [source])
