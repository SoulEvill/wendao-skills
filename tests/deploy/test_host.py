"""Exercise the installed host with real maps and disposable Git repositories."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "deploy/t3"
PYTHON = [sys.executable, "-ISB"]


def write(path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)
    path.chmod(mode)


class HostTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="wd host ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "host"
        self.root.mkdir(mode=0o700)
        self.home = self.root / ".local/home"
        self.active = self.home / ".wendao-skills/active"
        self.catalog = self.root / "catalog"
        self.app = self.root / "app"
        self.env = dict(HOME=str(self.root), PATH=os.environ["PATH"],
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_ALLOW_PROTOCOL="file")
        self.cli = self.root / "bin/native"
        self.settings = self.root / ".local/host/userdata/settings.json"
        (self.root / "account").mkdir()
        write(self.cli, f'#!{sys.executable} -ISB\nimport json, os, sys\n'
              'print(json.dumps([os.getcwd(), sys.argv[1:], dict(os.environ)]))\n', 0o700)
        self.config = dict(coordinator="app", toolkit="catalog", port=4567,
                           cli=str(self.cli), codex_home=str(self.root / "account"),
                           path=["/usr/bin", "/bin"], workspaces={})
        for repo in [self.app, self.catalog, self.root / "knowledge"]:
            self.git(self.root, "init", "-q", "-b", "main", repo)
            if repo.name == "knowledge":
                write(repo / "packs/terms.md", "Shared terms")
            else:
                project = "example/" + repo.name
                data = json.dumps(dict(version=1, project=project, checkout=repo.name,
                                       source=dict(git="knowledge", ref="refs/heads/main"),
                                       areas=dict(project=dict(on=["README.md"], docs=["packs/terms.md"]))))
                cases = "routes." + repo.name + ".json"
                write(self.root / ("workspace." + repo.name + ".json"), data)
                write(self.root / cases, json.dumps([dict(changed=["README.md"],
                                                         documents=["packs/terms.md"], unmatched=[])]))
                self.config["workspaces"][repo.name] = dict(project=project, cases=cases,
                                                           sha256=hashlib.sha256(data.encode()).hexdigest())
            if repo == self.catalog:
                shutil.copytree(ROOT / "skills", repo / "skills", ignore=shutil.ignore_patterns("__pycache__"))
                shutil.copytree(KIT, repo / "deploy/t3", ignore=shutil.ignore_patterns("__pycache__"))
            self.record(repo)
        self.pin = self.git(self.catalog, "rev-parse", "HEAD")
        self.profile = self.root / "t3-host.json"
        self.layout = self.home / ".config/wd-roadmap.json"
        write(self.profile, json.dumps(self.config))
        write(self.root / "roadmap-layout.json", '{"version":1}')
        write(self.root / "toolkit.commit", self.pin)

    def git(self, cwd, *args):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=t@example.invalid",
                                        "-C", cwd, *args], env=self.env, text=True, stderr=subprocess.PIPE).strip()

    def record(self, repo):
        self.git(repo, "add", ".")
        self.git(repo, "commit", "--allow-empty", "-qm", "fixture")

    def call(self, *args, ok=True, cwd=None, input=None):
        result = subprocess.run(args, env=self.env, cwd=cwd or self.root, text=True,
                                input=input, capture_output=True, timeout=30)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def admin(self, action, *args, **kwargs):
        return self.call(*PYTHON, KIT / "host.py", action, "--root", self.root,
                         "--commit", self.pin, *args, **kwargs)

    def install(self):
        self.admin("stage")
        self.assertFalse(self.active.is_symlink())
        self.admin("bind")

    def test_offline_and_unmanaged_shortcut(self):
        self.admin("stage")
        write(self.root / "t3", "owned elsewhere")
        self.assertIn("t3", self.admin("bind", ok=False).stderr)
        self.assertEqual((self.root / "t3").read_text(), "owned elsewhere")
        self.assertFalse(self.active.is_symlink())
        (self.root / "t3").unlink()
        self.admin("bind")
        self.admin("setup", "--offline")
        self.call("./t3", "preflight")
        self.assertFalse((self.root / ".runtime").exists())
        self.assertFalse((self.root / ".local/host").exists())

    def test_explicit_offline_map_pins(self):
        self.cli.unlink()
        self.install()
        self.admin("setup", "--offline")
        self.assertFalse(list(self.root.glob("workspace.*.json.sha256")))
        self.admin("bind", "--init-map-pins")
        for name, spec in self.config["workspaces"].items():
            pin = self.root / f"workspace.{name}.json.sha256"
            self.assertEqual(pin.read_bytes(), (spec["sha256"] + "\n").encode())
            self.assertEqual(pin.stat().st_mode & 0o7777, 0o600)
            self.assertEqual(pin.stat().st_nlink, 1)
        pin = self.root / "workspace.app.json.sha256"
        pin.write_bytes(pin.read_bytes().rstrip(b"\n"))
        pin.chmod(0o400)
        before = pin.stat()
        self.admin("bind", "--init-map-pins")
        self.assertEqual((pin.stat().st_ino, pin.stat().st_mtime_ns), (before.st_ino, before.st_mtime_ns))
        self.assertEqual(pin.stat().st_mode & 0o7777, 0o400)
        self.admin("setup", "--offline", "--init-map-pins", ok=False)
        self.assertFalse(self.settings.exists())

    def test_invalid_map_pins_leave_bind_untouched(self):
        self.admin("stage")
        pin = self.root / "workspace.catalog.json.sha256"
        digest = self.config["workspaces"]["catalog"]["sha256"]

        def reject():
            self.admin("bind", "--init-map-pins", ok=False)
            self.assertFalse((self.root / "workspace.app.json.sha256").exists())
            self.assertFalse(self.active.is_symlink())
            self.assertFalse((self.root / "t3").is_symlink())

        self.root.chmod(0o755)
        reject()
        self.root.chmod(0o700)
        routes = self.root / "routes.catalog.json"
        original = routes.read_bytes()
        routes.write_text("[]")
        reject()
        routes.write_bytes(original)
        for data, mode in ((digest, 0o644), (digest, 0o700), (digest.upper(), 0o600),
                           (self.config["workspaces"]["app"]["sha256"], 0o600)):
            write(pin, data, mode)
            reject()
            self.assertEqual(pin.read_text(), data)
        pin.unlink()
        other = self.root / "other"
        write(other, digest)
        pin.symlink_to(other)
        reject()
        self.assertTrue(pin.is_symlink())
        pin.unlink()
        pin.hardlink_to(other)
        reject()
        self.assertEqual(other.stat().st_nlink, 2)

    def test_map_pins_refuse_linked_or_nested_operator_before_creation(self):
        self.config["cli"] = str(self.root / ".runtime/t3")
        write(self.profile, json.dumps(self.config))
        self.admin("stage")
        metadata = self.root / ".git"
        write(metadata, f"gitdir: {self.catalog}/.git\n")
        self.admin("bind", "--init-map-pins", ok=False)
        metadata.unlink()
        metadata.symlink_to(self.catalog / ".git")
        self.admin("bind", "--init-map-pins", ok=False)
        metadata.unlink()
        self.git(self.root, "init", "-q")
        write(metadata / "info/exclude", "/workspace.*.json.sha256\n")
        self.git(self.root.parent, "init", "-q")
        self.admin("bind", "--init-map-pins", ok=False)
        self.assertFalse(list(self.root.glob("workspace.*.json.sha256")))
        self.assertFalse(self.active.is_symlink())

    def test_operator_git_can_track_maps_but_never_map_pins(self):
        self.git(self.root, "init", "-q", "-b", "main")
        self.config["cli"] = str(self.root / ".runtime/t3")
        write(self.profile, json.dumps(self.config))
        self.admin("stage")
        self.git(self.root, "add", "workspace.app.json", "workspace.catalog.json")
        self.admin("bind", "--init-map-pins", ok=False)
        self.assertFalse(list(self.root.glob("workspace.*.json.sha256")))
        write(self.root / ".git/info/exclude", "/workspace.*.json.sha256\n")
        self.admin("bind", "--init-map-pins")
        pin = self.root / "workspace.catalog.json.sha256"
        self.git(self.root, "add", "-f", pin.name)
        self.admin("bind", "--init-map-pins", ok=False)
        self.git(self.root, "commit", "-qm", "tracked pin")
        self.git(self.root, "rm", "--cached", pin.name)
        pin.unlink()
        self.admin("bind", "--init-map-pins", ok=False)
        self.assertFalse(pin.exists())

    def version_cli(self, banner="t3 v0.1.18"):
        write(self.cli, f'#!{sys.executable} -ISB\nimport os, sys\n'
              'assert sys.argv[1:] == ["--version"]\n'
              f'assert os.environ["HOME"] == {str(self.home)!r}\n'
              f'assert os.environ["T3CODE_HOME"] == {str(self.root / ".local/host")!r}\n'
              f'print({banner!r})\n', 0o700)

    def test_startup_checks_native_version_and_keeps_preflight_offline(self):
        self.cli.unlink()
        self.install()
        self.call("./t3", "preflight")
        self.assertFalse(self.settings.exists())
        write(self.settings, '{"defaultRuntimeMode":"approval-required"}')
        self.assertIn("executable", self.call("./t3", "check-startup", ok=False).stderr)
        self.version_cli()
        self.cli.chmod(0o600)
        self.assertIn("executable", self.call("./t3", "check-startup", ok=False).stderr)
        for banner in ("other v0.1.18", "t3 v0.1.180", "t3 v0.1.19"):
            self.version_cli(banner)
            self.assertIn("t3 v0.1.18", self.call("./t3", "check-startup", ok=False).stderr)
        self.config["expected_t3_version"] = "0.1.19"
        write(self.profile, json.dumps(self.config))
        self.env.update(HOME=str(self.app), T3CODE_HOME="wrong")
        self.call("./t3", "check-startup")
        self.call("./t3", "check-startup", "--headless", ok=False)
        native = self.cli.rename(self.root / "elsewhere")
        self.cli.symlink_to(native)
        self.call("./t3", "check-startup", ok=False)

    def test_startup_checks_settings_and_routes_without_repair(self):
        self.install()
        self.version_cli()
        self.call("./t3", "check-startup", ok=False)
        self.assertFalse(self.settings.exists())
        settings = '{"defaultRuntimeMode":"full-access","keep":1}'
        write(self.settings, settings)
        self.assertIn("defaultRuntimeMode", self.call("./t3", "check-startup", ok=False).stderr)
        self.assertEqual(self.settings.read_text(), settings)
        self.config["expected_runtime_mode"] = "full-access"
        write(self.profile, json.dumps(self.config))
        self.call("./t3", "check-startup")
        write(self.root / "routes.catalog.json", "[]")
        self.call("./t3", "check-startup", ok=False)

    def test_startup_requires_matching_installed_portfolio(self):
        self.install()
        self.version_cli()
        write(self.settings, '{"defaultRuntimeMode":"approval-required"}')
        native = self.root / ".local/host"
        profile = self.home / ".config/wd-portfolio.json"
        data = dict(home=str(native), workflows=str(native / "workflows"), cli=str(self.root / "t3"),
                    coordinator="app", projects={"app": str(self.app)}, bindings={"app": "example-app"})
        write(profile, json.dumps(data))
        workflow = native / "workflows/wd-portfolio.ts"
        self.call("./t3", "preflight")
        self.call("./t3", "check-startup", ok=False)
        self.assertFalse(workflow.exists())
        self.call(*PYTHON, self.active / "wd-portfolio/install.py", profile)
        original = workflow.read_bytes()
        write(self.catalog / "skills/wd-portfolio/install.py", "raise SystemExit(31)")
        self.call("./t3", "check-startup")
        profile.unlink()
        self.call("./t3", "check-startup", ok=False)
        self.assertFalse(profile.exists())
        for change in (dict(home=str(self.home)), dict(cli=sys.executable), dict(limit=1)):
            with self.subTest(change=change):
                changed = json.dumps(dict(data, **change))
                write(profile, changed)
                self.call("./t3", "check-startup", ok=False)
                self.assertEqual(profile.read_text(), changed)
                self.assertEqual(workflow.read_bytes(), original)
        write(profile, json.dumps(data))
        workflow.write_bytes(original + b"\n")
        self.assertIn("different installed definition", self.call("./t3", "check-startup", ok=False).stderr)
        self.assertEqual(workflow.read_bytes(), original + b"\n")

    def test_pass_through_loopback_and_environment(self):
        self.install()
        write(self.settings, '{"defaultRuntimeMode":"approval-required"}')
        denied = {"T3CODE_LAN", "T3CODE_TAILSCALE_SERVE", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
                  "GH_TOKEN", "GIT_DIR", "CONTEXT_EXPECT_MAP", "CONTEXT_SESSION_DIR", "PYTHONPATH"}
        self.env.update(dict.fromkeys(denied, "fake"))
        self.env.update(HOME=str(self.app), T3CODE_HOME="wrong", CODEX_HOME="wrong", HTTPS_PROXY="proxy")
        for args in ([], ["--headless"], ["thread", "list", "--json", "two words", ""]):
            cwd, flags, env = json.loads(self.call("./t3", *args).stdout)
            if len(args) > 1:
                self.assertEqual((cwd, flags), (str(self.root), args))
            else:
                self.assertEqual(cwd, str(self.app))
                self.assertEqual(flags, ["--host", "127.0.0.1", "--port", "4567",
                                         "--auto-bootstrap-project-from-cwd",
                                         *(["--no-browser"] if args else []), str(self.app)])
            self.assertFalse(denied.intersection(env))
            self.assertEqual(env["HOME"], str(self.home))
            self.assertEqual(env["CODEX_HOME"], self.config["codex_home"])
            self.assertEqual(env["T3CODE_HOME"], str(self.root / ".local/host"))
            self.assertEqual(env["T3CODE_TELEMETRY_TIER"], "off")
            self.assertEqual(env["OTEL_SDK_DISABLED"], "true")
            self.assertEqual(env["HTTPS_PROXY"], "proxy")
            self.assertEqual(env["PATH"], "/usr/bin:/bin")
        self.call("./t3", "--headless", "--host", "0.0.0.0", ok=False)
        self.env["CONTEXT_WORKSPACE"] = "wrong"
        self.call("./t3", "--headless", ok=False)

    def test_linked_worktree_and_bound_home(self):
        self.install()
        linked = self.root / "linked"
        self.git(self.app, "worktree", "add", "-q", "--detach", linked)
        for home in (self.home, self.root):
            self.env["HOME"] = str(home)
            data = json.loads(self.call(self.root / "brief", "--json", cwd=linked).stdout)
            self.assertEqual(data["documents"][0]["text"], "Shared terms")
        self.call(self.root / "brief", "--preview", cwd=self.catalog, ok=False)
        fake = self.root / "fake"
        write(fake / ".git", (linked / ".git").read_text())
        self.call(self.root / "brief", "--preview", cwd=fake, ok=False)

    def test_missing_checkout_or_knowledge_fails_preflight_without_repair(self):
        self.install()
        for repo in (self.app, self.catalog, self.root / "knowledge"):
            with self.subTest(repo=repo.name):
                absent = repo.rename(self.root / "absent")
                self.call("./t3", "preflight", ok=False)
                self.assertFalse(repo.exists())
                absent.rename(repo)
        self.call("./t3", "preflight")

    def test_map_and_routes(self):
        self.install()
        for path in ("workspace.app.json", "routes.catalog.json"):
            file = self.root / path
            original = file.read_text()
            file.write_text(original + " " if path.startswith("workspace") else "[]")
            self.call("./t3", "preflight", ok=False)
            file.write_text(original)
        self.call("./t3", "preflight")

    def test_reject_placeholder_and_unrelated_fingerprints(self):
        self.install()
        spec = self.config["workspaces"]["catalog"]
        for digest in ("0" * 64, self.config["workspaces"]["app"]["sha256"]):
            with self.subTest(digest=digest):
                spec["sha256"] = digest
                write(self.profile, json.dumps(self.config))
                self.admin("check", ok=False)
                self.call("./t3", "preflight", ok=False)

    def test_damage_and_all_clients(self):
        self.install()
        self.admin("check")
        for name in (".agents", ".cursor", ".claude"):
            links = self.home / name / "skills"
            self.assertEqual(len(list(links.iterdir())), 5)
            link = links / "wd-workspace"
            target = link.readlink()
            link.unlink()
            link.symlink_to(self.active / "wd-context")
            self.admin("check", ok=False)
            self.admin("bind", ok=False)
            link.unlink()
            link.symlink_to(target)
        self.layout.write_text('{"version":1,"keep":true}')
        self.admin("check", ok=False)
        self.admin("bind", ok=False)
        self.assertTrue(json.loads(self.layout.read_bytes())["keep"])
        self.layout.write_bytes((self.root / "roadmap-layout.json").read_bytes())
        reader = self.active / "wd-context/scripts/brief.py"
        reader.chmod(0o600)
        reader.write_text('raise SystemExit("DAMAGE")')
        reader.chmod(0o400)
        self.assertNotIn("DAMAGE", self.call("./t3", "preflight", ok=False).stderr)
        self.admin("stage", ok=False)
        self.assertIn("DAMAGE", reader.read_text())

    def test_explicit_layout_refresh_and_reversal(self):
        self.install()
        source = self.root / "roadmap-layout.json"
        original = self.layout.read_bytes()
        updated = b'{"version":1,"locations":{}}'
        source.write_bytes(updated)
        self.admin("check", ok=False)
        self.admin("bind", ok=False)
        self.assertEqual(self.layout.read_bytes(), original)
        self.call("./t3", "preflight")
        self.call("./t3", "thread", "list", "--json")
        self.call(self.root / "brief", "--preview", cwd=self.app)
        flag = "--refresh-layout-from"
        old, new = (hashlib.sha256(data).hexdigest() for data in (original, updated))
        self.admin("bind", flag, new, ok=False)
        self.admin("check", flag, old, ok=False)
        self.assertEqual(self.layout.read_bytes(), original)
        self.admin("bind", flag, old)
        self.assertEqual(self.layout.read_bytes(), updated)
        self.assertEqual(self.layout.stat().st_mode & 0o777, 0o600)
        self.admin("check")
        source.write_bytes(original)
        self.admin("bind", flag, old, ok=False)
        self.admin("bind", flag, new)
        self.assertEqual(self.layout.read_bytes(), original)
        self.layout.unlink()
        self.layout.symlink_to(source)
        self.admin("bind", flag, old, ok=False)
        self.assertTrue(self.layout.is_symlink())
        self.assertEqual(source.read_bytes(), original)

    def test_minimal_path_and_explicit_python(self):
        self.install()
        write(self.settings, '{"defaultRuntimeMode":"approval-required"}')
        self.env["PATH"] = "/usr/bin:/bin"
        for command in ([self.root / "Open.command"], [*PYTHON, self.root / "t3"]):
            cwd, flags, _ = json.loads(self.call(*command, cwd=self.home).stdout)
            self.assertEqual(cwd, str(self.app))
            self.assertEqual(flags[:2], ["--host", "127.0.0.1"])

    def test_preprovisioned_launch_requires_reviewed_settings_without_codex(self):
        self.config["codex_home"] = str(self.root / "missing-account")
        write(self.profile, json.dumps(self.config))
        self.admin("stage", ok=False)
        del self.config["codex_home"]
        self.env["CODEX_HOME"] = "inherited"
        write(self.profile, json.dumps(self.config))
        self.install()
        self.call("./t3", ok=False)
        self.assertFalse(self.settings.exists())
        self.call("./t3", "--version")
        for data in ('{}', '{"defaultRuntimeMode":"full-access","keep":1}', '[]'):
            write(self.settings, data)
            for args in (["./t3", "--headless"], ["./Open.command"], ["./t3", "serve"], ["./t3", "app"]):
                self.call(*args, ok=False)
            self.assertEqual(self.settings.read_text(), data)
        write(self.settings, '{"defaultRuntimeMode":"approval-required","keep":1}')
        self.assertNotIn("CODEX_HOME", json.loads(self.call("./t3").stdout)[2])
        self.assertEqual(json.loads(self.settings.read_bytes())["keep"], 1)
        self.config["expected_runtime_mode"] = "full-access"
        write(self.profile, json.dumps(self.config))
        self.call("./t3", ok=False)
        write(self.settings, '{"defaultRuntimeMode":"full-access","keep":1}')
        self.call("./t3", "--headless")
        self.assertEqual(json.loads(self.settings.read_bytes())["keep"], 1)

    def test_release_stays_read_only_and_rejects_extra_files(self):
        self.install()
        self.call("./t3", "preflight")
        self.assertFalse(list(self.active.rglob("__pycache__")))
        directory = self.active / "deploy/t3"
        self.assertEqual(directory.stat().st_mode & 0o777, 0o500)
        directory.chmod(0o700)
        write(directory / ".DS_Store", "untracked")
        directory.chmod(0o500)
        self.call("./t3", "--version", ok=False)
        self.admin("check", ok=False)

    def test_redirects_and_bad_pin(self):
        outside = self.root / "elsewhere"
        outside.mkdir()
        (self.root / ".local").symlink_to(outside)
        self.admin("stage", ok=False)
        self.assertFalse(list(outside.iterdir()))
        (self.root / ".local").unlink()
        self.admin("stage")
        (self.home / ".cursor").symlink_to(outside)
        self.admin("bind", ok=False)
        self.assertFalse(list(outside.iterdir()))
        (self.home / ".cursor").unlink()
        self.active.symlink_to(outside)
        self.admin("bind", ok=False)
        self.active.unlink()
        write(self.root / "toolkit.commit", "HEAD")
        self.admin("bind", ok=False)
        self.assertFalse(self.active.is_symlink())
        self.profile.chmod(0o644)
        self.admin("stage", ok=False)

    def test_installed_feedback_survives_upgrade_and_rollback(self):
        self.install()
        self.env["HOME"] = str(self.home)
        self.call("bash", self.home / ".agents/skills/wd-meta-skill-loop/scripts/msl", "init")
        msl = self.home / ".meta-skill-loop/bin/msl"
        name = "wd-pr-review"
        original = self.pin
        self.call(msl, "add", name)
        self.call(msl, "feedback", "add", name, "-t", "Review scope", "--session", "none",
                  input="Requested feedback: clarify the scope of review.\n")
        self.call(msl, "link", name, ok=False)
        self.admin("check")
        entry, = (self.home / ".meta-skill-loop/skills" / name / "feedback").glob("*.md")
        record = entry.read_text()
        self.assertIn(f"version: {original}\n", record)
        self.assertIn(f"source_path: ~/.wendao-skills/{original}/{name}\n", record)
        self.assertRegex(record, r"content_sha256: [0-9a-f]{64}\n")

        write(self.catalog / "skills" / name / "README.md", "second release")
        self.record(self.catalog)
        self.pin = self.git(self.catalog, "rev-parse", "HEAD")
        self.admin("stage")
        for pin in (self.pin, original):
            self.pin = pin
            write(self.root / "toolkit.commit", pin)
            self.admin("bind")
            self.assertIn("release changed", self.call(msl, "status", name, ok=False).stderr)
            self.call("bash", self.home / ".agents/skills/wd-meta-skill-loop/scripts/msl", "init")
            self.assertIn(pin, self.call(msl, "status", name).stdout)
            self.admin("check")
            self.assertEqual(entry.read_text(), record)

    def test_upgrade_and_rollback_only_committed_blobs(self):
        self.install()
        write(self.settings, '{"defaultRuntimeMode":"approval-required"}')
        original = self.pin
        readme = Path("wd-workspace/README.md")
        old = (self.active / readme).read_bytes()
        write(self.catalog / "skills" / readme, "second release")
        self.record(self.catalog)
        self.pin = self.git(self.catalog, "rev-parse", "HEAD")
        write(self.catalog / "deploy/t3/host.py", "raise SystemExit('checkout executed')")
        write(self.catalog / "skills" / readme, "unchecked")
        self.admin("stage")
        self.assertEqual(self.active.readlink(), Path(original))
        write(self.root / "toolkit.commit", "HEAD")
        self.call("./t3", "thread", "list", "--json", ok=False)
        write(self.root / "toolkit.commit", self.pin)
        self.admin("check", ok=False)
        self.call("./t3", "preflight", ok=False)
        self.call("./t3", "--headless", ok=False)
        self.call("./t3", "thread", "list", "--json")
        self.assertEqual(self.active.readlink(), Path(original))
        self.admin("bind")
        self.assertEqual((self.active / readme).read_text(), "second release")
        self.call("./t3", "--headless")
        write(self.root / "toolkit.commit", original)
        self.pin = original
        self.admin("bind")
        self.assertEqual((self.active / readme).read_bytes(), old)
        self.admin("check")

    def test_status_uses_local_projection_and_private_profile(self):
        import datetime
        self.install()
        view = self.root / "wd-portfolio-view.json"
        native = self.root / ".local/host"
        native.mkdir()
        profile = self.home / ".config/wd-portfolio.json"
        data = dict(home=str(native), cli=str(self.cli), projects={"app": str(self.app)},
                    coordinator="app", view=str(view))
        write(profile, json.dumps(data))
        write(view, json.dumps(dict(version=1, items=[{"id": "A-1"}],
                                    generatedAt=datetime.datetime.now(datetime.timezone.utc).isoformat())))
        self.assertEqual(json.loads(self.call("./status", "view").stdout)["items"][0]["id"], "A-1")
        data["cli"] = str(self.catalog / "fake")
        write(profile, json.dumps(data))
        self.assertIn("binding", self.call("./status", "view", ok=False).stderr)

    def test_status_caller_scope_and_installed_adapter(self):
        import datetime
        self.install()
        linked = self.root / "view-only"
        self.git(self.app, "worktree", "add", "-q", "--detach", linked)
        native = self.root / ".local/host"
        native.mkdir()
        view = self.root / "wd-portfolio-view.json"
        write(view, json.dumps(dict(version=1, items=[{"id": "A-1"}],
                                    generatedAt=datetime.datetime.now(datetime.timezone.utc).isoformat())))
        profile = self.home / ".config/wd-portfolio.json"
        write(profile, json.dumps(dict(
            home=str(native), workflows=str(native / "workflows"), cli=str(self.root / "t3"),
            projects={"app": str(self.app), "worker": str(self.catalog)},
            bindings={"app": "example-app", "worker": "example-worker"},
            coordinator="app", view=str(view), readCheckouts=[str(linked)], allowCliPayloads=True)))
        portfolio = self.home / ".agents/skills/wd-portfolio"
        self.call(*PYTHON, portfolio / "install.py", profile)
        direct = [*PYTHON, portfolio / "wd.py", "--profile", profile]
        marker = native / "called"
        write(self.cli, '#!/bin/sh\nprintf "%s\\n" "$PWD" "$@" > "$T3CODE_HOME/called"\n'
              'echo \'{"run":{"runId":"example","status":"completed","result":{"ok":true}}}\'\n', 0o700)
        shortcut = self.root / "status"
        for cwd in (self.root, self.app):
            self.call(shortcut, "pulse", cwd=cwd)
            self.assertEqual(marker.read_text().splitlines()[:4], [str(self.root), "workflow", "start", "wd-pulse"])
            marker.unlink()
        for home in (self.root, self.home):
            self.env["HOME"] = str(home)
            result = self.call(*direct, "view", cwd=linked)
            self.assertEqual(json.loads(result.stdout)["items"][0]["id"], "A-1")
            for cwd in (self.catalog, linked, self.root / "knowledge"):
                with self.subTest(home=home, cwd=cwd):
                    self.call(*direct, "pulse", cwd=cwd, ok=False)
                    self.call(shortcut, "pulse", cwd=cwd, ok=False)
                    self.assertFalse(marker.exists())

    def test_checkout_cannot_supply_host_configuration_or_executables(self):
        self.install()
        write(self.app / "python3", "#!/bin/sh\nexit 1\n", 0o700)
        self.env["PATH"] = str(self.app)
        self.call("./t3", "preflight")
        fake = self.app / "native"
        write(fake, "#!/bin/sh\necho wrong\n", 0o700)
        self.config["cli"] = str(fake)
        write(self.profile, json.dumps(self.config))
        self.call("./t3", "--version", ok=False)
        self.config["cli"] = str(self.cli)
        self.config["path"] = [str(self.app)]
        write(self.profile, json.dumps(self.config))
        self.admin("check", ok=False)
        self.profile.unlink()
        self.profile.symlink_to(fake)
        self.admin("check", ok=False)

    def test_private_host_repository_with_independent_products(self):
        self.git(self.root, "init", "-q", "-b", "main")
        write(self.root / ".git/info/exclude", "/.runtime/\n/.local/\n/t3-host.json\n")
        runtime = self.root / ".runtime"
        tools = runtime / "bin"
        tools.mkdir(parents=True)
        git_link = tools / "git"
        git_link.symlink_to(shutil.which("git", path="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"))
        native = runtime / "t3-0.1.18/t3"
        native.parent.mkdir()
        self.cli.rename(native)
        self.config["cli"] = str(native)
        del self.config["path"]
        write(self.profile, json.dumps(self.config))
        write(self.settings, '{"defaultRuntimeMode":"approval-required"}')
        self.install()
        self.admin("setup", "--offline")
        cwd, _, env = json.loads(self.call("./t3", "--headless").stdout)
        self.assertEqual(cwd, str(self.app))
        self.assertEqual(env["HOME"], str(self.home))
        self.assertEqual(env["T3CODE_HOME"], str(self.root / ".local/host"))
        self.assertIn(str(tools), env["PATH"].split(":"))
        self.assertFalse(self.git(self.root, "ls-files", "--", ".runtime", ".local", "t3-host.json"))

        linked = self.root / ".local/host/worktrees/app/linked"
        self.git(self.app, "worktree", "add", "-q", "--detach", linked)
        self.call(self.root / "brief", "--preview", cwd=linked)
        nested = runtime / "other/repo"
        sibling = self.root / "extra"
        for repo in (nested, sibling):
            self.git(self.root, "init", "-q", repo)
        for repo in (self.app, self.catalog, self.root / "knowledge", sibling, linked, nested):
            with self.subTest(repo=repo.name):
                fake = repo / "bin/native"
                write(fake, "#!/bin/sh\necho wrong\n", 0o700)
                self.config["cli"] = str(fake)
                write(self.profile, json.dumps(self.config))
                self.call("./t3", "--version", ok=False)
                self.config["cli"] = str(native)
                self.config["path"] = [str(fake.parent)]
                write(self.profile, json.dumps(self.config))
                self.admin("check", ok=False)
                del self.config["path"]
                write(self.profile, json.dumps(self.config))
                link = tools / "provider"
                link.symlink_to(fake)
                self.call("./t3", "--version", ok=False)
                link.unlink()
        indirect = self.app / "redirect"
        indirect.symlink_to(native)
        link.symlink_to(indirect)
        self.call("./t3", "--version", ok=False)
        link.unlink()
        self.admin("check")
        self.git(self.root, "add", "-f", "t3-host.json")
        self.admin("check", ok=False)

    def test_documented_bootstrap_and_rejected_checksum(self):
        # Rehearse the published commands with a dirty checkout and isolated home.
        script = (KIT / "README.md").read_text().split("```sh\n")[1].split("```")[0]
        self.env.update(ROOT=str(self.root), PIN=self.pin, HOST_SHA256="wrong", PYTHON=sys.executable)
        write(self.catalog / "deploy/t3/host.py", "raise SystemExit(31)")
        self.assertIn("Unapproved bootstrap", self.call("/bin/sh", "-c", script, ok=False).stderr)
        self.assertFalse(self.active.parent.exists())
        self.env["HOST_SHA256"] = hashlib.sha256((KIT / "host.py").read_bytes()).hexdigest()
        bind = (KIT / "README.md").read_text().split("```sh\n")[2].split("```")[0]
        self.call("/bin/sh", "-c", script + bind)
        self.assertEqual(self.active.readlink(), Path(self.pin))
