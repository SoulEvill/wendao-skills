"""Drive independently installed tools with private, disposable Git histories."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from test_context import git

CATALOG = Path(__file__).resolve().parents[2]
TOOLS = CATALOG / "skills"
APP = "evaluation/simulator/clock.py"
TERMS = "packs/shared/terms.md"
BOUND = "packs/simulator/boundaries.md"
TRACKING = "work/tracking/roadmap.md"


def commit(repo, message):
    git(repo, "add", ".")
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


def put(repo, name, text):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="portable workspace ")
        self.addCleanup(tmp.cleanup)
        self.home = home = Path(tmp.name).resolve()
        self.env = dict(HOME=str(home), PATH=os.environ["PATH"], GIT_ALLOW_PROTOCOL="",
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.tool = home / "only-workspace"
        shutil.copytree(TOOLS / "wd-workspace", self.tool)
        self.ws = self.tool / "scripts/workspace.py"
        self.reader = TOOLS / "wd-context/scripts/brief.py"
        self.raw = (self.tool / "assets/workspace.json").read_bytes()
        self.cases = self.tool / "assets/routes.json"
        self.map = home / "workspace.json"
        self.named = home / "workspace.service.json"
        self.pin = home / "workspace.service.json.sha256"
        self.app = home / "service"
        self.notes = home / "knowledge"
        for repo in (self.app, self.notes):
            repo.mkdir()
            git(repo, "init", "-qb", "main")
        put(self.app, "README.md", "service")
        self.base = commit(self.app, "baseline")
        put(self.app, APP, "clock = 1")
        self.head = commit(self.app, "implement")
        for key, val in ((TERMS, "Terms"), (BOUND, "Clock rules"), (TRACKING, "PRIVATE_TRACKER"),
                         ("work/tickets/assignment.md", "PRIVATE_WRITER"),
                         ("packs/web/display.md", "UNRELATED_UI")):
            put(self.notes, key, val)
        self.rev = commit(self.notes, "notes")
        self.sha = hashlib.sha256(self.raw).hexdigest()
        self.project = ["--project", "example/service"]

    def call(self, *args, data=b"", fail=False, cwd=None, reader=False):
        result = subprocess.run([sys.executable, "-IBS", self.reader if reader else self.ws,
                                 *args], input=data, env=self.env, cwd=cwd or self.app,
                                timeout=12, capture_output=True)
        if fail:
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stdout, b"")
            self.assertNotIn(b"Traceback", result.stderr)
            self.assertNotIn(b"PRIVATE_", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def init(self, data=None, fail=False):
        return self.call("init", *self.project, "--workspace", self.map, "--cases",
                         self.cases, data=self.raw if data is None else data, fail=fail)

    def read(self, *args):
        return self.call(*args, "--expect-map", self.sha, "--json", reader=True)

    def check(self, *args, packet=None, fail=False):
        return self.call("review", *self.project, "--expect-map", self.sha, "--base",
                         self.base, "--head", self.head, "--revision", self.rev, *args,
                         data=json.dumps(packet).encode(), fail=fail)

    def test_single_source(self):
        subprocess.run([sys.executable, "-IBS", CATALOG / "scripts/build_workspace_contract.py",
                        "--check"], check=True, cwd=self.home, env=self.env)

    def test_shared_parent_keeps_same_task_and_session_separate(self):
        other = self.home / "worker"
        notes = self.home / "worker-notes"
        for repo in (other, notes):
            repo.mkdir()
            git(repo, "init", "-qb", "main")
        put(other, "README.md", "worker")
        commit(other, "worker")
        put(notes, TERMS, "Worker terms")
        put(notes, "work/tickets/assignment.md", "PRIVATE_WORKER")
        worker_rev = commit(notes, "worker notes")
        cfg = json.loads(self.raw)
        cfg.update(project="example/jobs", checkout="worker")
        cfg["source"]["git"] = notes.name
        self.named.write_bytes(self.raw)
        (self.home / "workspace.worker.json").write_text(json.dumps(cfg))
        for app, project, rev, plan in (
            (self.app, "example/service", self.rev, "PRIVATE_WRITER"),
            (other, "example/jobs", worker_rev, "PRIVATE_WORKER"),
        ):
            linked = self.home / (app.name + "-trees") / "feature"
            git(app, "worktree", "add", "-q", "--detach", str(linked))
            pin = self.call("--start", "release", "--task", "assignment", cwd=app, reader=True)
            self.assertEqual(pin["revision"], rev)
            for repo in (app, linked):
                with self.subTest(repo=repo):
                    check = self.call("check", "--project", project, cwd=repo)
                    self.assertEqual(check["workspace_sha256"], pin["workspace_sha256"])
                    args = ("--session", "release", "--json")
                    shared = self.call(*args, cwd=repo, reader=True)
                    self.assertEqual((shared["project"], shared["revision"]), (project, rev))
                    self.assertNotIn("PRIVATE_", str(shared))
                    writer = self.call(*args, "--resume", cwd=repo, reader=True)
                    self.assertEqual(writer["documents"][-1]["text"], plan)

    def test_named_route_preserves_historical_default_pin(self):
        (self.home / "workspace.service-copy.json").write_bytes(self.raw + b" ")
        self.call("--preview", reader=True, fail=True)
        self.call("check", *self.project, fail=True)
        self.init()
        self.read("--start", "old", "--task", "assignment")
        receipt = self.home / ".local/sessions/workspace.json/old.json"
        before = receipt.read_bytes()
        put(self.notes, TERMS, "New terms")
        latest = commit(self.notes, "advance")
        self.named.write_bytes(self.raw)  # Even identical bytes have a distinct receipt directory.
        self.assertIn(b"Unknown session", self.call("--session", "old", reader=True, fail=True))
        self.assertEqual(self.read("--start", "old")["revision"], latest)
        old = self.read("--workspace", self.map, "--session", "old", "--resume")
        self.assertEqual(old["revision"], self.rev)
        self.assertIn("PRIVATE_WRITER", str(old))
        self.named.unlink()
        self.assertEqual(self.read("--session", "old")["revision"], self.rev)
        self.assertEqual(receipt.read_bytes(), before)

    def test_named_route_overrides_and_digest_guards(self):
        self.init()
        raw = self.raw + b"\n"
        self.named.write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        for reader, args in ((True, ("--preview", "--json")), (False, ("check", *self.project))):
            with self.subTest(reader=reader):
                self.assertEqual(self.call(*args, reader=reader)["workspace_sha256"], digest)
                for flag, env in ((self.sha, None), (None, self.sha),
                                  (self.sha, digest), (digest, self.sha)):
                    if env:
                        self.env["CONTEXT_EXPECT_MAP"] = env
                    extra = ("--expect-map", flag) if flag else ()
                    error = self.call(*args, *extra, reader=reader, fail=True)
                    self.assertIn(b"fingerprint", error)
                    self.env.pop("CONTEXT_EXPECT_MAP", None)
                self.env["CONTEXT_WORKSPACE"] = str(self.map)
                self.assertEqual(self.call(*args, reader=reader)["workspace_sha256"], self.sha)
                explicit = self.call(*args, "--workspace", self.named, reader=reader)
                self.assertEqual(explicit["workspace_sha256"], digest)
                del self.env["CONTEXT_WORKSPACE"]

    def test_invalid_named_entry_never_uses_valid_default(self):
        self.init()
        self.read("--preview")
        alternate = self.home / "alternate.json"
        alternate.write_bytes(self.raw)

        def rejected(kind):
            with self.subTest(kind=kind):
                self.call("--preview", reader=True, fail=True)
                self.call("check", *self.project, fail=True)

        self.named.mkdir()
        rejected("directory")
        self.named.rmdir()
        for target in (self.map, "missing"):
            self.named.symlink_to(target)
            rejected(f"symlink to {target}")
            self.named.unlink()
        os.link(alternate, self.named)
        rejected("hardlink")
        self.named.unlink()
        self.named.write_bytes(b"{")
        rejected("malformed")
        self.named.write_bytes(self.raw.replace(b'"service"', b'"knowledge"'))
        rejected("wrong checkout")
        self.named.write_bytes(self.raw)
        self.named.chmod(0)
        if not os.access(self.named, os.R_OK):  # Privileged users can still read mode 000.
            rejected("unreadable")

    def test_named_preview_needs_no_knowledge_source(self):
        self.init()
        self.named.write_bytes(self.raw.replace(b'"knowledge"', b'"absent"'))
        preview = self.call("--preview", "--json", "--changed", APP, reader=True)
        digest = hashlib.sha256(self.named.read_bytes()).hexdigest()
        self.assertEqual(preview["workspace_sha256"], digest)
        self.assertEqual([doc["path"] for doc in preview["documents"]], [TERMS, BOUND])
        self.assertTrue(all("text" not in doc for doc in preview["documents"]))
        self.call("--check", reader=True, fail=True)

    def test_host_pin_checked_before_knowledge_checkout(self):
        self.init()
        self.map.write_bytes(self.raw.replace(b'"knowledge"', b'"missing"'))
        error = self.call("check", *self.project, "--expect-map", self.sha, fail=True)
        self.assertIn(b"fingerprint", error)
        self.env["CONTEXT_EXPECT_MAP"] = self.sha
        for args in ((), ("--start", "new"), ("--preview",)):
            self.assertIn(b"fingerprint", self.call(*args, reader=True, fail=True))
        self.assertFalse((self.home / ".local").exists())
        self.map.write_bytes(self.raw)
        self.read("--preview")
        self.call("--expect-map", "0"*64, reader=True, fail=True)

    def test_primary_pin_follows_worktree_across_homes_and_overrides(self):
        self.init()
        linked = self.home / "trees/feature"
        git(self.app, "worktree", "add", "-q", "--detach", str(linked))
        provider = self.home / "provider"
        provider.mkdir()
        self.env["HOME"] = str(provider)
        self.pin.write_text(self.sha + "\n")
        self.pin.chmod(0o600)
        override = self.home / "alternate.json"
        raw = self.raw.replace(b'"knowledge"', b'"missing"')
        override.write_bytes(raw)
        other = hashlib.sha256(raw).hexdigest()
        for fake in (linked / self.pin.name, provider / self.pin.name,
                     linked.parent / "workspace.feature.json.sha256", self.home / "alternate.json.sha256"):
            fake.write_text(other + "\n")
            fake.chmod(0o600)
        direct = self.call("--json", "--workspace", self.map, cwd=linked, reader=True)
        self.assertEqual(direct["revision"], self.rev)
        self.assertNotIn("changed", direct)
        error = self.call("--workspace", override, cwd=linked, reader=True, fail=True)
        self.assertIn(b"fingerprint", error)
        for reader, args in ((True, ()), (True, ("--start", "blocked")),
                             (True, ("--preview",)), (False, ("check", *self.project))):
            with self.subTest(args=args):
                error = self.call(*args, "--workspace", override, "--expect-map", other,
                                  reader=reader, cwd=linked, fail=True)
                self.assertIn(b"fingerprint", error)
        self.env.update(CONTEXT_WORKSPACE=str(override), CONTEXT_EXPECT_MAP=other)
        self.assertIn(b"fingerprint", self.call(reader=True, fail=True))
        self.assertFalse((self.home / ".local").exists())

    def test_primary_pin_requires_one_private_regular_digest(self):
        self.init()
        self.pin.mkdir()
        self.call("--preview", reader=True, fail=True)
        self.pin.rmdir()
        target = self.app / "proposed"
        target.write_text(self.sha)
        target.chmod(0o600)
        for src in (target, "dangling"):
            self.pin.symlink_to(src)
            self.call("--preview", reader=True, fail=True)
            self.pin.unlink()
        os.link(target, self.pin)
        self.call("check", *self.project, fail=True)
        self.pin.unlink()
        self.pin.write_text(self.sha)
        self.pin.chmod(0o644)
        self.call("--preview", reader=True, fail=True)
        self.pin.chmod(0o600)
        for bad in ("", self.sha.upper(), self.sha[:-1], " " + self.sha, self.sha + "\r\n",
                    self.sha + "\n" + self.sha):
            self.pin.write_bytes(bad.encode())
            self.call("--preview", reader=True, fail=True)
        self.pin.write_text(self.sha)
        self.pin.chmod(0o400)
        self.read("--preview")

    def test_primary_pin_in_private_parent_is_untracked(self):
        git(self.home, "init", "-qb", "main")
        self.named.write_bytes(self.raw)
        self.pin.write_text(self.sha)
        self.pin.chmod(0o600)
        self.read("--preview")
        put(self.home, ".gitignore", "workspace.*\n")
        git(self.home, "add", ".gitignore")
        git(self.home, "commit", "-qm", "private operator layout")
        linked = self.home / "trees/nested/feature"
        git(self.app, "worktree", "add", "-q", "--detach", str(linked))
        provider = self.home / "provider"
        provider.mkdir()
        for home in (self.home, provider):
            self.env["HOME"] = str(home)
            for repo in (self.app, linked / "evaluation/simulator"):
                with self.subTest(home=home.name, repo=repo.name):
                    self.assertEqual(self.call("--json", cwd=repo, reader=True)["revision"], self.rev)
                    self.assertEqual(self.call("check", *self.project, cwd=repo)["workspace_sha256"],
                                     self.sha)
        git(self.home, "add", "-f", "--", self.pin.name)
        self.assertIn(b"untracked", self.call("--preview", cwd=linked, reader=True, fail=True))
        git(self.home, "commit", "-qm", "tracked pin")
        self.assertIn(b"untracked", self.call("--json", cwd=linked, reader=True, fail=True))
        git(self.home, "rm", "--cached", "--", self.pin.name)
        self.assertIn(b"untracked", self.call("check", *self.project, fail=True))

    def test_primary_pin_rejects_linked_parent(self):
        linked = self.home / "other-tree"
        git(self.notes, "worktree", "add", "-q", "--detach", str(linked))
        app = self.app.rename(linked / self.app.name)
        (linked / self.named.name).write_bytes(self.raw)
        pin = linked / self.pin.name
        pin.write_text(self.sha)
        pin.chmod(0o600)
        self.assertIn(b"linked Git", self.call("--preview", cwd=app, reader=True, fail=True))

    def test_primary_pin_rejects_enclosing_product_checkout(self):
        git(self.home, "init", "-qb", "main")
        nested = self.home / "nested"
        nested.mkdir()
        app = self.app.rename(nested / self.app.name)
        self.notes.rename(nested / self.notes.name)
        (nested / self.named.name).write_bytes(self.raw)
        self.assertEqual(self.call("--json", cwd=app, reader=True)["revision"], self.rev)
        pin = nested / self.pin.name
        pin.write_text(self.sha)
        pin.chmod(0o600)
        self.assertIn(b"outside Git", self.call("--preview", cwd=app, reader=True, fail=True))
        git(nested, "init", "-qb", "main")
        self.assertIn(b"outside Git", self.call("check", *self.project, cwd=app, fail=True))

    def test_primary_pin_and_session_must_agree(self):
        self.named.write_bytes(self.raw)
        self.pin.write_text(self.sha)
        self.pin.chmod(0o600)
        self.call("--start", "old", reader=True)
        self.named.write_bytes(self.raw + b" ")
        self.assertIn(b"fingerprint", self.call(reader=True, fail=True))
        self.pin.write_text(hashlib.sha256(self.named.read_bytes()).hexdigest())
        self.assertIn(b"map changed", self.call("--session", "old", reader=True, fail=True))
        self.assertIn(b"fingerprint", self.call("--expect-map", self.sha, reader=True, fail=True))
        self.env["CONTEXT_EXPECT_MAP"] = self.sha
        self.assertIn(b"fingerprint", self.call(reader=True, fail=True))

    def test_stable_assignment_slot_replays_each_committed_note(self):
        self.init()
        self.pin.write_text(self.sha)
        self.pin.chmod(0o600)
        first = self.read("--start", "job-a", "--task", "assignment")
        put(self.notes, "work/tickets/assignment.md", "PRIVATE_NEXT")
        latest = commit(self.notes, "next assignment")
        second = self.read("--start", "job-b", "--task", "assignment")
        self.assertEqual((first["revision"], second["revision"]), (self.rev, latest))
        for receipt, body in ((first, "PRIVATE_WRITER"), (second, "PRIVATE_NEXT")):
            args = ("--session", receipt["session"])
            writer = self.read(*args, "--resume")
            self.assertEqual(writer["workspace_sha256"], self.sha)
            self.assertEqual(writer["revision"], receipt["revision"])
            self.assertEqual(writer["documents"][-1]["text"], body)
            self.assertNotIn("PRIVATE_", str(self.read(*args)))
        self.assertEqual(self.map.read_bytes(), self.raw)

    def test_compare_only_registered_public_topics_at_local_ref(self):
        cfg = json.loads(self.raw)
        support = "packs/global/support.md"
        findings = "packs/global/upstream-skills.md"
        cfg["areas"]["support"] = {"on": [], "docs": ["packs/policy/support.md", support]}
        cfg["areas"]["recommendations"] = {"on": [], "docs": [findings]}
        self.map.write_text(json.dumps(cfg))
        topics = self.reader.parents[1] / "references/global"
        public = (topics / "support.md").read_bytes()
        put(self.notes, "packs/policy/support.md", "PRIVATE_POLICY")
        put(self.notes, support, "PRIVATE_CHANGED")
        changed = commit(self.notes, "local adaptation")
        (self.notes / support).write_bytes(public)
        args = ("--compare-public", "support")
        result = self.call(*args, reader=True)
        self.assertEqual(result, dict(area="support", revision=changed, status="changed",
                                      public_sha256=hashlib.sha256(public).hexdigest(),
                                      accepted_sha256=hashlib.sha256(b"PRIVATE_CHANGED").hexdigest()))
        missing = self.call("--compare-public", "recommendations", reader=True)
        self.assertEqual(missing["status"], "missing")
        self.assertIsNone(missing["accepted_sha256"])
        (self.notes / findings).write_bytes((topics / "upstream-skills.md").read_bytes())
        accepted = commit(self.notes, "adopt both")
        for area in ("support", "recommendations"):
            report = self.call("--compare-public", area, reader=True)
            self.assertEqual((report["revision"], report["status"]), (accepted, "identical"))
            self.assertEqual(report["public_sha256"], report["accepted_sha256"])
        for extra in (("--session", "old"), ("--revision", changed), ("--task", "assignment"),
                      ("--start", "no"), ("--preview",), ("--changed", APP)):
            self.call(*args, *extra, reader=True, fail=True)
        self.assertFalse((self.home / ".local").exists())
        self.assertEqual(git(self.notes, "status", "--porcelain"), "")
        self.assertIn(b"fingerprint", self.call(*args, "--expect-map", "0"*64, reader=True, fail=True))
        (self.notes / support).unlink()
        (self.notes / support).symlink_to("../policy/support.md")
        commit(self.notes, "link to private policy")
        self.assertIn(b"regular file", self.call(*args, reader=True, fail=True))
        cfg["areas"]["support"]["docs"] = [TERMS]
        self.map.write_text(json.dumps(cfg))
        self.assertIn(b"explicit-only", self.call(*args, reader=True, fail=True))
        cfg["source"] = {"github": "example/knowledge", "ref": "main"}
        self.map.write_text(json.dumps(cfg))
        error = self.call("--compare-public", "recommendations", reader=True, fail=True)
        self.assertIn(b"local Git", error)

    def test_shallow_history_is_not_a_complete_comparison(self):
        self.init()
        (self.app / ".git/shallow").write_text(self.base + "\n")
        self.assertIn(b"shallow", self.check("--paths-only", fail=True))

    def test_review_uses_original_commit_graph(self):
        self.init()
        (self.app / ".git/info/grafts").write_text(self.head + "\n")
        self.assertEqual(self.check("--paths-only")["merge_base"], self.base)

    def test_hex_branch_cannot_be_a_revision(self):
        self.init()
        self.head = "a" * (64 if len(self.head) == 40 else 40)
        git(self.app, "branch", self.head, "HEAD")
        self.check("--paths-only", fail=True)
        self.head = git(self.app, "rev-parse", "HEAD")
        packet = self.read("--changed", APP)
        self.rev = "b" * (64 if len(self.rev) == 40 else 40)
        git(self.notes, "branch", self.rev, "HEAD")
        self.check("--emit", packet=dict(packet, revision=self.rev), fail=True)

    def test_review_binds_each_path_even_when_the_same_rules_match(self):
        self.init()
        second = "evaluation/simulator/zone.py"
        put(self.app, second, "pass")
        self.head = commit(self.app, "second simulator file")
        partial = self.read("--changed", APP)
        self.check("--emit", packet=partial, fail=True)
        good = self.read("--changed", second, "--changed", APP)
        self.assertEqual(self.check(packet=good)["changed"], [APP, second])
        self.check(packet=dict(good, changed=[APP]), fail=True)

    def test_same_path_reuses_guidance_but_verifies_each_head(self):
        self.init()
        first = self.head
        packet = self.read("--changed", APP)
        put(self.app, APP, "clock = 2")
        second = commit(self.app, "adjust clock")
        self.assertNotEqual(first, second)
        self.assertEqual(self.read("--changed", APP), packet)

        # Verify the older comparison while the checkout is already at the newer head.
        for head in (first, second):
            with self.subTest(head=head):
                self.head = head
                proof = self.check("--emit", packet=packet)
                self.assertTrue(proof["verified"])
                self.assertEqual((proof["base"], proof["head"]), (self.base, head))
                self.assertEqual(proof["changed"], [APP])
                self.assertEqual(proof["knowledge"], self.rev)
                self.assertEqual(proof["evidence"], packet)

    def test_external_session_state_survives_read_only_layout(self):
        self.init()
        state = self.home / "private state"
        state.mkdir(mode=0o700)
        self.env["CONTEXT_SESSION_DIR"] = str(state)
        self.call("check", *self.project, "--expect-map", self.sha)
        self.read("--start", "work", "--task", "assignment")
        self.assertFalse((self.home / ".local").exists())
        self.assertEqual(len(list(state.rglob("work.json"))), 1)
        self.assertNotIn("PRIVATE_", str(self.read("--session", "work")))
        self.assertIn("PRIVATE_WRITER", str(self.read("--session", "work", "--resume")))
        for bad in ("relative", str(self.app), str(self.notes), str(self.home / "absent")):
            self.env["CONTEXT_SESSION_DIR"] = bad
            self.call("--start", "reject", reader=True, fail=True)

    def assert_state_rejected(self, state):
        self.env["CONTEXT_SESSION_DIR"] = str(state)
        before = set(state.iterdir())
        with self.subTest(command="check"):
            self.call("check", *self.project, "--expect-map", self.sha, fail=True)
        with self.subTest(command="preview"):
            self.call("--preview", reader=True, fail=True)
        with self.subTest(command="start"):
            self.call("--start", "reject", reader=True, fail=True)
        self.assertEqual(set(state.iterdir()), before)

    def test_state_cannot_be_inside_another_registered_worktree(self):
        self.init()
        for repo in (self.app, self.notes):
            with self.subTest(repo=repo.name):
                linked = self.home / ("other " + repo.name)
                git(repo, "worktree", "add", "-q", "--detach", str(linked))
                state = linked / "nested/state"
                state.mkdir(parents=True, mode=0o700)
                self.assert_state_rejected(state)

    def test_state_cannot_be_a_checkout_or_have_a_linked_git_marker(self):
        self.init()
        state = self.home / "state"
        state.mkdir(mode=0o700)
        (state / ".git").symlink_to("missing")
        self.assert_state_rejected(state)
        (state / ".git").unlink()
        git(state, "init", "-qb", "main")
        self.assert_state_rejected(state)

    def test_read_only_operator_mount_and_worktree_use_same_external_state(self):
        self.init()
        linked = self.home / "linked"
        git(self.app, "worktree", "add", "-q", "--detach", str(linked))
        state = self.home / "private"
        state.mkdir(mode=0o700)
        self.env.update(CONTEXT_SESSION_DIR=str(state), CONTEXT_EXPECT_MAP=self.sha,
                        CONTEXT_WORKSPACE=str(self.map))
        self.home.chmod(0o500)
        try:
            self.call("check", *self.project, "--expect-map", self.sha, "--cases", self.cases)
            self.read("--start", "same", "--task", "assignment")
            packet = self.call("--session", "same", "--changed", APP, "--json",
                               reader=True, cwd=linked)
            self.assertEqual(packet["revision"], self.rev)
            self.assertEqual(packet["changed"], [APP])
            self.assertNotIn("PRIVATE_", str(packet))
            self.assertTrue(self.check("--session", "same", packet=packet)["verified"])
        finally:
            self.home.chmod(0o700)
        self.assertFalse((self.home / ".local").exists())

    def test_isolated_creation_no_overwrite_or_note_reads(self):
        # No readable documents for this run. Only route and binding metadata should matter.
        git(self.notes, "switch", "--orphan", "blank")
        self.assertEqual(self.init()["route_cases"], 3)
        self.assertEqual(self.map.stat().st_mode & 0o777, 0o600)
        self.init(fail=True)
        self.assertEqual(self.map.read_bytes(), self.raw)
        self.assertFalse((self.home / ".local").exists())
        self.assertFalse(list(self.tool.rglob("__pycache__")))

    def test_rejected_input_does_not_register(self):
        cfg = json.loads(self.raw)
        for raw in (b"{}", self.raw.replace(b'"version": 1', b'"version": 1, "version": 1'),
                    self.raw.replace(b'"version": 1', b'"version": 2'),
                    self.raw.replace(b"packs/shared/terms.md", TRACKING.encode()),
                    self.raw.replace(b"service\"", b"../service\""),
                    self.raw.replace(b'"knowledge"', json.dumps(str(self.notes)).encode()),
                    self.raw.replace(b'"knowledge"', b'"../knowledge"'),
                    json.dumps(dict(cfg, postStartCommand="touch should-never-exist")).encode()):
            with self.subTest(raw=raw[:35]):
                self.init(raw, fail=True)
                self.assertFalse(self.map.exists())
        self.assertFalse((self.app / "should-never-exist").exists())

    def test_wrong_route_expectation_cannot_install(self):
        cases = json.loads(self.cases.read_text())
        cases[0]["documents"] = [TERMS]
        self.cases.write_text(json.dumps(cases))
        self.init(fail=True)
        self.assertFalse(self.map.exists())

    def test_devcontainer_style_mount_and_linked_worktree(self):
        self.init()
        linked = self.home / "linked"
        git(self.app, "worktree", "add", "-q", "--detach", str(linked))
        self.env["CONTEXT_WORKSPACE"] = str(self.map)
        result = self.call("check", *self.project, "--expect-map", self.sha, cwd=linked)
        self.assertEqual(result["knowledge"], "unverified")
        self.call("check", "--project", "another", fail=True)
        self.call("check", *self.project, "--expect-map", "", fail=True)
        self.call("check", *self.project, cwd=self.notes, fail=True)
        self.map.write_bytes(self.raw + b" ")
        self.call("check", *self.project, "--expect-map", self.sha, fail=True)
        self.env["CONTEXT_WORKSPACE"] = str(linked / "workspace.json")
        (linked / "workspace.json").write_bytes(self.raw)
        self.call("check", *self.project, cwd=linked, fail=True)

    def test_tracking_is_explicit_and_retirable(self):
        self.init()
        self.assertIn("PRIVATE_TRACKER", str(self.read("--task", "roadmap")))
        self.call("--resume", "--json", reader=True, fail=True)
        self.assertNotIn("PRIVATE_TRACKER", str(self.read()))
        self.assertNotIn("PRIVATE_TRACKER", str(self.read("--changed", APP)))
        cfg = json.loads(self.raw)
        del cfg["tasks"]["roadmap"]
        self.map.write_text(json.dumps(cfg))
        (self.notes / TRACKING).unlink()
        commit(self.notes, "retire working note")
        self.call("--task", "roadmap", reader=True, fail=True)
        self.call("--changed", APP, "--expect-map", self.sha, reader=True, fail=True)
        self.sha = hashlib.sha256(self.map.read_bytes()).hexdigest()
        self.assertEqual(len(self.read("--changed", APP)["documents"]), 2)

    def test_review_matches_pin_after_latest_moves(self):
        self.named.write_bytes(self.raw)
        self.read("--start", "ticket", "--task", "assignment")
        put(self.notes, BOUND, "changed policy")
        commit(self.notes, "new policy")
        reader = self.read("--session", "ticket", "--changed", APP)
        self.assertEqual(reader["revision"], self.rev)
        self.assertEqual(reader["session"], "ticket")
        proof = self.check("--session", "ticket", packet=reader)
        self.assertEqual(proof["documents"], [TERMS, BOUND])
        self.assertNotIn("Clock rules", str(proof))
        emitted = self.check("--session", "ticket", "--emit", packet=reader)
        self.assertEqual(emitted["evidence"], reader)
        self.assertNotIn("PRIVATE_", str(emitted))
        self.assertNotIn("UNRELATED_UI", str(emitted))
        self.check("--session", "other", packet=reader, fail=True)
        del reader["session"]
        self.check("--session", "ticket", "--emit", packet=reader, fail=True)
        self.check(packet=self.read("--changed", APP), fail=True)

    def test_from_git_example_uses_isolated_python(self):
        guide = (self.tool / "references/review.md").read_text(encoding="utf-8")
        self.assertIn("python3 -IB scripts/workspace.py review --from-git", guide)

    def test_from_git_matches_frozen_reader_without_writer_notes(self):
        self.init()
        second = "evaluation/simulator/time zone.py"
        put(self.app, second, "pass")
        self.head = commit(self.app, "second routed file")
        put(self.notes, BOUND, "PRIVATE_NEWER")
        commit(self.notes, "move knowledge head")
        packet = self.read("--revision", self.rev, "--changed", second, "--changed", APP)
        proof = self.check(packet=packet)
        self.assertEqual(proof["changed"], [APP, second])
        self.assertNotIn("evidence", proof)
        self.assertEqual(self.check("--from-git"), proof)
        writer = self.read("--changed", APP, "--task", "assignment")
        emitted = self.check("--from-git", "--emit", packet=writer)
        self.assertEqual(emitted, dict(proof, evidence=packet))
        self.assertNotIn("PRIVATE_", str(emitted))
        self.assertNotIn("UNRELATED_UI", str(emitted))

    def test_from_git_requires_local_source_and_no_session(self):
        self.init()
        for args in (("--paths-only",), ("--session", "ticket"), ("--session", "")):
            self.check("--from-git", *args, fail=True)
        self.assertIn(b"fingerprint", self.check("--from-git", "--expect-map", "0"*64, fail=True))
        cfg = json.loads(self.raw)
        cfg["source"] = {"github": "example/knowledge", "ref": "main"}
        self.map.write_text(json.dumps(cfg))
        self.sha = hashlib.sha256(self.map.read_bytes()).hexdigest()
        self.assertIn(b"local Git", self.check("--from-git", "--emit", fail=True))

    def test_from_git_checks_committed_blob_type_text_and_total_bytes(self):
        self.init()
        path = self.notes / BOUND
        path.unlink()
        path.symlink_to("../../work/tickets/assignment.md")
        self.rev = commit(self.notes, "link to a private note")
        self.check("--from-git", "--emit", fail=True)
        path.unlink()
        for data in (b"bad\0text", b"\xff"):
            path.write_bytes(data)
            self.rev = commit(self.notes, "invalid document")
            self.check("--from-git", "--emit", fail=True)
        remaining = 32768 - len("Terms")
        path.write_bytes(b"PRIVATE_BODY".ljust(remaining + 1, b"x"))
        self.rev = commit(self.notes, "one byte over the shared budget")
        error = self.check("--from-git", "--emit", fail=True)
        self.assertIn(b"32 KiB", error)
        self.assertIn(b"Narrow", error)
        path.write_bytes(b"x" * remaining)
        self.rev = commit(self.notes, "exactly at budget")
        self.assertTrue(self.check("--from-git")["verified"])

    def test_review_rejects_wrong_role_forged_body_and_extra_keys(self):
        self.init()
        good = self.read("--changed", APP)
        self.check(packet=good)
        fake = copy.deepcopy(good)
        fake["documents"][0]["text"] = "PRIVATE_TRACKER"
        for malformed in (fake, dict(good, project="other"), dict(good, version=True),
                          dict(good, workspace_sha256="0"*64), dict(good, revision="a"*40),
                          dict(good, documents=good["documents"][:1]),
                          dict(good, debug="PRIVATE_WRITER"),
                          self.read("--changed", APP, "--task", "assignment"),
                          self.read("--changed", APP, "--task", "roadmap")):
            self.check("--emit", packet=malformed, fail=True)
        for option in (("--task", "assignment"), ("--resume",), ("--start", "new")):
            self.check(*option, packet=good, fail=True)

    def test_empty_and_unmatched_changes_stop(self):
        self.init()
        self.head = self.base
        self.check("--paths-only", fail=True)
        put(self.app, "unknown.py", "new file")
        self.head = commit(self.app, "unrouted change")
        self.assertIn(b"unknown.py", self.check("--paths-only", fail=True))
        self.assertIn(b"unknown.py", self.check("--from-git", "--emit", fail=True))

    def test_relative_diff_configuration_cannot_hide_paths(self):
        self.init()
        git(self.app, "config", "diff.relative", "true")
        sub = self.app / "evaluation"
        relative = self.check("--repo", sub, "--paths-only")
        self.assertEqual(relative["changed"], [APP])
        put(self.app, "unrelated.py", "outside working directory")
        self.head = commit(self.app, "unrouted sibling")
        self.check("--repo", sub, "--paths-only", fail=True)
        self.check("--repo", sub, "--emit", packet=self.read("--changed", APP), fail=True)

    def test_ignored_submodule_cannot_hide_an_unmatched_path(self):
        self.init()
        put(self.app, ".gitmodules", '[submodule "dep"]\n path = dep\n ignore = all\n')
        git(self.app, "update-index", "--add", "--cacheinfo", "160000," + self.base + ",dep")
        git(self.app, "add", ".gitmodules")
        git(self.app, "commit", "-qm", "ignore updates")
        self.base = git(self.app, "rev-parse", "HEAD")
        git(self.app, "update-index", "--add", "--cacheinfo", "160000," + self.head + ",dep")
        put(self.app, APP, "clock = 2")
        git(self.app, "add", APP)
        git(self.app, "commit", "-qm", "move gitlink and change clock")
        self.head = git(self.app, "rev-parse", "HEAD")
        self.assertIn("dep", git(self.app, "diff", "--ignore-submodules=none", "--name-only",
                                  self.base, self.head).splitlines())
        self.check("--paths-only", fail=True)
        self.check("--emit", packet=self.read("--changed", APP), fail=True)

    def test_rename_across_areas_and_diverged_base(self):
        self.init()
        initial = self.head
        git(self.app, "switch", "-qc", "rename")
        dest = "web/clock moved.py"
        (self.app / "web").mkdir()
        (self.app / APP).rename(self.app / dest)
        self.head = commit(self.app, "move across areas")
        git(self.app, "switch", "-q", "main")
        put(self.app, "base-only", "not part of this PR")
        self.base = commit(self.app, "base moves independently")
        paths = self.check("--paths-only")
        self.assertEqual(paths["merge_base"], initial)
        self.assertEqual(paths["changed"], [APP, dest])
        self.check(packet=self.read("--changed", dest), fail=True)
        self.check(packet=self.read("--changed", APP, "--changed", dest))
