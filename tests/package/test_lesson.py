"""Exercise the standalone lesson CLI using synthetic files only."""
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / "skills/wd-context/scripts/lesson.py"


class LessonTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="private lesson ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = self.root / "packs/lessons"
        self.store.mkdir(mode=0o700, parents=True)
        self.packet = self.root / "packet.json"
        self.target = self.store / "lesson-ci-evidence.md"
        self.today = datetime.now(timezone.utc).date()
        self.fields = dict(version=1, id="ci-evidence", audience="example-team",
                           source="example/toolkit", revision="a" * 40,
                           observed=str(self.today - timedelta(days=1)),
                           expires=str(self.today + timedelta(days=30)),
                           scope="Checking an installed CLI",
                           lesson="Old CI covered a pinned revision. Check the installed version separately.")
        self.write()

    def write(self, **changes):
        self.packet.write_text(json.dumps({**self.fields, **changes}), encoding="utf-8")

    def cli(self, action, *args, error=None):
        result = subprocess.run(
            [sys.executable, "-IBS", SCRIPT, action, self.packet, "--store", self.store,
             "--audience", "example-team", *args], cwd=self.root, capture_output=True,
            text=True, timeout=5, stdin=subprocess.DEVNULL,
        )
        if error:
            self.assertEqual(result.returncode, 2, result)
            self.assertIn(error, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(result.stdout)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def accept(self):
        digest = self.cli("review")["sha256"]
        return self.cli("import", "--reviewed-sha256", digest)

    def test_review_binds_every_byte_and_rejects_packet_substitution(self):
        review = self.cli("review")
        self.assertEqual(review["packet"], self.fields)
        self.assertEqual(review["sha256"], hashlib.sha256(self.packet.read_bytes()).hexdigest())
        self.assertEqual(list(self.store.iterdir()), [])
        self.cli("import", error="--reviewed-sha256")
        for change in (dict(lesson="Different advice"), dict(revision="b" * 40)):
            self.write(**change)
            self.cli("import", "--reviewed-sha256", review["sha256"], error="digest")
        self.assertEqual(list(self.store.iterdir()), [])

    def test_private_import_duplicate_and_rollback(self):
        other = self.store / "other.md"
        other.write_text("Keep this.")
        result = self.accept()
        self.assertEqual(result["status"], "imported")
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o600)
        self.assertIn(self.fields["lesson"], self.target.read_text())
        self.assertIn(self.fields["revision"], self.target.read_text())
        original = self.target.read_bytes()
        duplicate = self.accept()
        self.assertEqual(duplicate["status"], "duplicate")
        self.assertNotIn("receipt", duplicate)
        self.assertEqual(self.target.read_bytes(), original)
        self.cli("rollback", "--receipt", result["receipt"])
        self.assertEqual(list(self.store.iterdir()), [other])
        self.assertEqual(other.read_text(), "Keep this.")

    def test_lesson_ids_cannot_create_instruction_files(self):
        for key in ("agents", "claude", "gemini", "copilot-instructions", "skill"):
            with self.subTest(key=key):
                self.write(id=key)
                result = self.accept()
                expected = self.store / f"lesson-{key}.md"
                self.assertEqual(result["destination"], str(expected))
                self.assertEqual(list(self.store.iterdir()), [expected])
                self.cli("rollback", "--receipt", result["receipt"])
                self.assertFalse(expected.exists())

    def test_rejects_bad_schema_provenance_audience_and_dates(self):
        for change, message in (
            (dict(version=True), "version"), (dict(version=1.0), "version"),
            (dict(version=2), "version"), (dict(version="1"), "version"),
            (dict(reviewed=True), "v1 fields"), (dict(lesson="  "), "lesson"),
            (dict(scope="a\nb"), "scope"), (dict(source="file:///private"), "source"),
            (dict(revision="main"), "revision"), (dict(audience="other-team"), "audience"),
            (dict(revision="0" * 40), "revision"),
            (dict(expires=str(self.today)), "expired"),
            (dict(observed=str(self.today + timedelta(days=1))), "window"),
            (dict(expires="2028-02-31"), "day"),
            (dict(id="../escape"), "lesson id"), (dict(id=".git"), "lesson id"),
            (dict(id="a/b"), "lesson id"), (dict(id="a\\b"), "lesson id"),
        ):
            with self.subTest(change=change):
                self.write(**change)
                digest = hashlib.sha256(self.packet.read_bytes()).hexdigest()
                self.cli("review", error=message)
                self.cli("import", "--reviewed-sha256", digest, error=message)
        for data, message in ((b'{"version":1,"version":1}', "duplicate packet key"),
                              (b"{}", "v1 fields"), (b"\xff", "UTF-8"),
                              (b"[" * 2000, "UTF-8"), (b"x" * 16385, "too large")):
            self.packet.write_bytes(data)
            self.cli("review", error=message)
        self.assertFalse(list(self.store.iterdir()))
        self.assertFalse((self.store.parent / "escape.md").exists())

    def test_documented_example_can_be_rolled_back_after_expiry(self):
        example = SCRIPT.with_suffix(".md").read_text().split("```json\n")[1].split("```")[0]
        self.packet.write_text(example)
        spec = importlib.util.spec_from_file_location("lesson", SCRIPT)
        lesson = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lesson)
        args = SimpleNamespace(action="review", packet=self.packet, store=self.store,
                               audience="example-team")
        with patch.object(lesson, "datetime") as clock:
            clock.now.return_value = datetime(2027, 1, 31, 23, 59, tzinfo=timezone.utc)
            args.reviewed_sha256 = lesson.run(args)["sha256"]
            args.action = "import"
            args.receipt = lesson.run(args)["receipt"]
            clock.now.return_value = datetime(2027, 2, 1, tzinfo=timezone.utc)
            with self.assertRaisesRegex(ValueError, "expired"):
                lesson.run(args)
            args.action = "rollback"
            self.assertEqual(lesson.run(args)["status"], "rolled-back")
        self.assertFalse(self.target.exists())

    def test_preserve_edits_conflicting_packet_and_later_import(self):
        first = self.accept()
        self.cli("rollback", "--receipt", "0" * 64, error="receipt")
        original = self.target.read_bytes()
        self.write(source="other/toolkit")
        digest = hashlib.sha256(self.packet.read_bytes()).hexdigest()
        self.cli("import", "--reviewed-sha256", digest, error="drift")
        self.cli("rollback", "--receipt", first["receipt"], error="drift")
        self.assertEqual(self.target.read_bytes(), original)
        self.write()
        self.cli("rollback", "--receipt", first["receipt"])
        second = self.accept()
        self.assertNotEqual(first["receipt"], second["receipt"])
        self.cli("rollback", "--receipt", first["receipt"], error="receipt")
        edited = self.target.read_bytes() + b"Later local edit.\n"
        self.target.write_bytes(edited)
        self.cli("review", error="drift")
        self.cli("import", "--reviewed-sha256", second["sha256"], error="drift")
        self.cli("rollback", "--receipt", second["receipt"], error="drift")
        self.assertEqual(self.target.read_bytes(), edited)

    def test_unsafe_files_and_directories(self):
        digest = self.cli("review")["sha256"]
        linked = self.root / "linked"
        linked.symlink_to(self.store.parent, target_is_directory=True)
        store = self.store
        self.store = linked / store.name
        self.cli("import", "--reviewed-sha256", digest, error="error:")
        self.store = store
        store.chmod(0o755)
        self.cli("import", "--reviewed-sha256", digest, error="0700")
        store.chmod(0o700)
        self.assertFalse(list(store.iterdir()))
        original = self.packet.read_bytes()
        self.target.symlink_to(self.packet)
        self.cli("import", "--reviewed-sha256", digest, error="error:")
        self.cli("rollback", "--receipt", digest, error="error:")
        self.assertTrue(self.target.is_symlink())
        self.target.unlink()
        self.target.hardlink_to(self.packet)
        self.cli("review", error="regular file")
        self.target.unlink()
        self.assertEqual(self.packet.read_bytes(), original)
        self.packet = linked.parent / "linked-packet"
        self.packet.symlink_to(self.root / "packet.json")
        self.cli("review", error="error:")
        self.packet = Path("packet.json")
        self.cli("review", error="absolute")

    def test_untrusted_markdown_is_literal_and_receipts_omit_body(self):
        self.write(lesson="![private](https://example.invalid/image)")
        result = self.accept()
        self.assertNotIn("example.invalid", json.dumps(result))
        line = next(line for line in self.target.read_text().splitlines() if "example.invalid" in line)
        self.assertTrue(line.startswith("    "))
