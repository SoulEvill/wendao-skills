"""Read back disposable lesson imports from independent physical roots."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[2] / "skills/wd-context/scripts"


class ReadbackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="lesson readback ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.host = self.root / "host" / "knowledge"
        self.mount = self.root / "container" / "mnt" / "knowledge"
        self.relative = Path("packs/lessons/lesson-example.md")
        self.file = self.host / self.relative
        self.file.parent.mkdir(mode=0o700, parents=True)
        self.today = datetime.now(timezone.utc).date()
        self.fields = dict(version=1, id="example", audience="example-team",
                           observed=str(self.today - timedelta(days=1)),
                           expires=str(self.today + timedelta(days=7)),
                           source="example/toolkit", revision="a" * 40,
                           scope="Synthetic check", lesson="Synthetic lesson text.")
        self.receipt = self.import_lesson()

    def cli(self, script, *args):
        return subprocess.run(
            [sys.executable, "-IBS", SCRIPTS / script, *args], cwd=self.root,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5,
        )

    def import_lesson(self):
        packet = self.root / "synthetic.json"
        packet.write_bytes(json.dumps(self.fields).encode())
        self.packet_digest = hashlib.sha256(packet.read_bytes()).hexdigest()
        result = self.cli("lesson.py", "import", packet, "--store", self.file.parent,
                          "--audience", "example-team", "--reviewed-sha256", self.packet_digest)
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)["receipt"]
        self.assertEqual(receipt, hashlib.sha256(self.file.read_bytes()).hexdigest())
        packet.unlink()
        return receipt

    def check(self, root, *, receipt=None, audience="example-team", key="example", error=None):
        result = self.cli("readback.py", "--root", root, "--id", key,
                          "--audience", audience, "--receipt", receipt or self.receipt)
        for output in (result.stdout, result.stderr):
            self.assertNotIn(self.fields["lesson"], output)
            self.assertNotIn(str(self.root), output)
            self.assertLess(len(output), 512)
        if error:
            self.assertEqual(result.returncode, 2, result)
            self.assertIn(error, result.stderr.split("error: ")[-1])
            self.assertFalse(result.stdout)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {"status": "verified", "receipt": self.receipt})

    def test_host_and_read_only_mount_without_packet(self):
        original = self.file.read_bytes()
        shutil.copytree(self.host, self.mount)
        mounted = self.mount / self.relative
        mounted.chmod(0o400)
        mounted.parent.chmod(0o500)
        self.addCleanup(mounted.parent.chmod, 0o700)
        self.check(self.host)
        self.check(self.mount)
        self.assertEqual(mounted.read_bytes(), original)
        self.assertEqual(self.file.read_bytes(), original)

    def test_drift_and_wrong_receipt(self):
        self.check(self.host, receipt=self.packet_digest, error="receipt")
        self.check(self.host, receipt="bad", error="receipt")
        shutil.copytree(self.host, self.mount)
        mounted = self.mount / self.relative
        edited = mounted.read_bytes().replace(b"lesson text", b"lesson test")
        mounted.write_bytes(edited)
        self.check(self.mount, error="receipt")
        self.assertEqual(mounted.read_bytes(), edited)
        self.check(self.host)

    def test_reimport_needs_new_receipt(self):
        previous = self.receipt
        self.file.unlink()
        self.receipt = self.import_lesson()
        self.check(self.host, receipt=previous, error="receipt")
        self.check(self.host)

    def test_wrong_audience_or_name_even_with_matching_bytes(self):
        self.check(self.host, audience="other-team", error="audience")
        self.file.rename(self.file.with_name("lesson-other.md"))
        self.check(self.host, key="other", error="wrong lesson id")

    def test_missing_wrong_layout_and_unsafe_inputs(self):
        self.check(self.mount, error="missing")
        self.mount.mkdir(parents=True)
        shutil.copyfile(self.file, self.mount / self.file.name)
        self.check(self.mount, error="missing")
        self.check(self.file.parent, error="missing")
        self.check(self.host, key="absent", error="missing")
        self.check(self.host, key="../example", error="invalid lesson id")
        self.check(self.host / ".." / self.host.name, error="absolute")
        self.check(self.host.relative_to(self.root), error="absolute")

    def test_linked_root_directory_and_file(self):
        mounted = self.mount / self.relative
        for target in (self.mount, self.mount / "packs", mounted.parent, mounted):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.symlink_to(self.host / target.relative_to(self.mount))
            self.check(self.mount, error="without links")
            target.unlink()
        os.link(self.file, mounted)
        self.check(self.mount, error="regular file")
        mounted.unlink()
        self.check(self.host)

    def test_freshness_and_format_even_with_matching_receipt(self):
        original = self.file.read_bytes()
        version = f'"version": {self.fields["version"]}'
        for old, new, error in (
            (self.fields["expires"], str(self.today), "expired"),
            (self.fields["observed"], str(self.today + timedelta(days=1)), "observation"),
            (self.fields["observed"], self.fields["lesson"], "invalid imported lesson"),
            (version, '"version": 99', "invalid imported lesson"),
            (version, f"{version}, {version}", "invalid imported lesson"),
            ("    {", "{", "invalid imported Markdown"),
            ("Import ID ", "Import ID z", "invalid imported Markdown"),
            ("      \"scope\"", "\"scope\"", "formatting"),
            ("Synthetic check", "x" * 32768, "too large"),
        ):
            with self.subTest(error=error, old=old):
                data = original.replace(old.encode(), new.encode())
                self.assertNotEqual(data, original)
                self.file.write_bytes(data)
                self.check(self.host, receipt=hashlib.sha256(data).hexdigest(), error=error)

    def test_help(self):
        result = self.cli("readback.py", "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        for flag in ("--root", "--id", "--receipt", "--audience"):
            self.assertIn(flag, result.stdout)
