"""Run the provisioning decisions offline, with no provider or network processes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy/t3"))
import apple


class AppleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="apple fixture ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        runtime = self.root / ".runtime"
        self.cli = runtime / ("t3-" + apple.T3) / "t3"
        self.host = SimpleNamespace(runtime=runtime, host=self.root / "host",
                                    config={"cli": str(self.cli)},
                                    environment=lambda: dict(CODEX_HOME="secret", HOME="private"))
        self.codex = runtime / "codex/node_modules/.bin/codex"
        self.claude = runtime / ("claude-" + apple.CLAUDE) / apple.NATIVE
        self.pin = runtime / "claude-local/claude"
        self.pin.parent.mkdir(parents=True)
        self.link = runtime / "bin/claude"
        self.system = self.root / "system"
        for path in (self.cli, self.codex, self.claude, *(self.system / n for n in
                                                        ("git", "python3", "node", "claude"))):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(mode=0o700)
        self.versions = {self.codex: "codex-cli " + apple.CODEX, self.cli: "t3 v" + apple.T3,
                         self.claude: apple.CLAUDE + " (Claude Code)"}

        def output(command, env, **kwargs):
            self.assertNotIn("CODEX_HOME", env)
            self.assertTrue(Path(env["HOME"]).is_relative_to(runtime))
            self.assertEqual(command[1:], ["--version"])
            return self.versions[command[0]]

        def run(command, **kwargs):
            self.assertEqual(command[:4], ["/usr/bin/codesign", "--verify", "--strict",
                                           "-R=" + apple.REQUIREMENT])
            self.assertEqual(command[4], self.claude)

        for item in (patch.object(apple, "SYSTEM", str(self.system)),
                     patch.object(apple.platform, "system", return_value="Darwin"),
                     patch.object(apple.platform, "machine", return_value="arm64"),
                     patch.object(subprocess, "check_output", side_effect=output),
                     patch.object(subprocess, "run", side_effect=run)):
            item.start()
            self.addCleanup(item.stop)

    def test_provider_selection_and_settings(self):
        apple.install(self.host, False)
        self.assertEqual(self.link.resolve(), self.system / "claude")
        settings = self.host.host / "userdata/settings.json"
        self.assertEqual(json.loads(settings.read_bytes()), {"defaultRuntimeMode": "approval-required"})
        settings.write_text('{"defaultRuntimeMode":"full-access","other":3}')
        apple.install(self.host, True)
        apple.install(self.host, False)
        self.assertEqual(self.link.resolve(), self.claude)
        self.assertEqual(self.pin.resolve(), self.claude)
        self.assertEqual(json.loads(settings.read_bytes()), dict(defaultRuntimeMode="full-access", other=3))
        settings.unlink()
        settings.symlink_to(self.root / "elsewhere")
        with self.assertRaisesRegex(ValueError, "linked"):
            apple.install(self.host, False)
        self.assertFalse(settings.exists())

    def test_pin_conflict_and_damaged_versions(self):
        apple.install(self.host, False)
        for target in ("missing", self.system / "claude", self.pin.parent):
            self.pin.symlink_to(target)
            with self.assertRaises((OSError, ValueError)):
                apple.install(self.host, False)
            self.pin.unlink()
        self.pin.touch(mode=0o700)
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            apple.install(self.host, True)
        self.pin.unlink()
        for path in self.versions:
            with self.subTest(path=path), patch.dict(self.versions, {path: "wrong"}):
                with self.assertRaisesRegex(ValueError, "Expected"):
                    apple.install(self.host, True)
                self.assertEqual(self.link.resolve(), self.system / "claude")
                self.assertFalse(self.pin.is_symlink())
        with patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, "codesign")):
            with self.assertRaises(subprocess.CalledProcessError):
                apple.install(self.host, True)
        self.assertEqual(self.link.resolve(), self.system / "claude")

    def test_command_conflict_and_failed_switch(self):
        apple.install(self.host, False)
        self.pin.touch(mode=0o700)
        cursor = self.link.with_name("cursor-agent")
        cursor.touch()
        (self.system / "cursor-agent").touch(mode=0o700)
        with self.assertRaisesRegex(ValueError, "Unmanaged"):
            apple.install(self.host, False)
        cursor.unlink()
        before = set(self.link.parent.iterdir())
        with patch.object(os, "replace", side_effect=OSError("failed")):
            with self.assertRaisesRegex(OSError, "failed"):
                apple.install(self.host, False)
        self.assertEqual(set(self.link.parent.iterdir()), before)
        self.assertEqual(self.link.resolve(), self.system / "claude")

    def test_platform_lock_and_checksum(self):
        with patch.object(apple.platform, "system", return_value="Linux"):
            with self.assertRaisesRegex(ValueError, "Apple silicon"):
                apple.install(self.host, False)
        for folder, package, version in [("claude-cli", "@anthropic-ai/claude-code", apple.CLAUDE),
                                          ("codex-cli", "@openai/codex", apple.CODEX)]:
            lock = json.loads((apple.HERE / folder / "package-lock.json").read_bytes())
            self.assertEqual(lock["packages"]["node_modules/" + package]["version"], version)

        def download(args, **kwargs):
            self.assertEqual(args[0], "/usr/bin/curl")
            args[args.index("--output") + 1].write_bytes(b"bad")

        with patch.object(subprocess, "run", side_effect=download):
            with self.assertRaisesRegex(ValueError, "checksum"):
                apple.t3(self.root / "new", {})
        self.assertFalse((self.root / "new").exists())

    def test_npm_build_checks_before_publication(self):
        dest = self.root / "new-codex"

        def build(args, cwd, **kwargs):
            self.assertEqual(args[:2], ["npm", "ci"])
            self.assertIn("--ignore-scripts", args)
            self.assertIn("--include=optional", args)
            self.assertEqual((cwd / "package-lock.json").read_bytes(),
                             (apple.HERE / "codex-cli/package-lock.json").read_bytes())
            binary = cwd / "node_modules/.bin/codex"
            binary.parent.mkdir(parents=True)
            binary.touch(mode=0o700)

        with patch.object(subprocess, "run", side_effect=build), \
                patch.object(subprocess, "check_output", return_value="wrong"):
            with self.assertRaisesRegex(ValueError, "Expected"):
                apple.npm("codex", dest, {"HOME": str(self.root)})
        self.assertFalse(dest.exists())
