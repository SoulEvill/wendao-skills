import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import subprocess

sys.path.insert(0,str(Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio"))
import wd, observe, install


class Host(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path=Path(t.name).resolve()

    def test_failed_attempt_needs_its_own_reconciliation(self):
        rows = {k: dict(id=k, state="Active", threads=[]) for k in ("DOC-1", "DOC-2")}
        def fact(event, revision=2):
            return dict(id=event, revision=revision, at="2027-01-01", thread="")
        facts = {"DOC-1": [fact("assignment-retry")], "DOC-2": [fact("assignment-first")]}
        config = dict(cli="test", projects={}, bindings={})
        failed = dict(run=dict(status="failed"), steps=[])
        reservations = [dict(key="portfolio-receipt/v1/assignment/"+k, value="DOC-1@2")
                        for k in ("first", "retry")]
        def call(_, *args):
            if args[0] == "store":
                return reservations
            self.assertEqual(args, ("show", "first"))
            return failed
        with patch.object(wd, "records", return_value=(rows, facts)), \
             patch.object(wd.observe, "observe", side_effect=lambda *a, **kw: ({}, {}, [])), \
             patch.object(wd.observe, "delegated", return_value={}), \
             patch.object(wd.views, "enrich", side_effect=lambda v, *a: v), \
             patch.object(wd, "call", side_effect=call):
            self.assertTrue(wd.snapshot(config)["failures"])
            facts["DOC-1"].append(fact("reconciled-first", 1))
            self.assertTrue(wd.snapshot(config)["failures"])
            facts["DOC-1"].append(fact("reconciled-first"))
            self.assertEqual(wd.snapshot(config)["failures"], [])
            failed["run"]["status"] = "completed"
            self.assertTrue(wd.snapshot(config)["failures"])
            failed["run"]["result"] = {"ok": True}
            self.assertTrue(wd.snapshot(config)["failures"])
            failed["run"]["result"] = {"ok": False, "message": "invalid evidence"}
            self.assertEqual(wd.snapshot(config)["failures"], [])
            failed["run"]["status"] = "waiting"
            self.assertEqual(wd.snapshot(config)["failures"], [])

    def test_private_view_fails_closed(self):
        f=self.path/"wd-portfolio-view.json"
        cfg=dict(view=str(f))
        def save(stamp):
            f.write_text(json.dumps(dict(version=1,generatedAt=stamp,items=[{"id":"DEMO-1"}])))
        save(wd.now())
        f.chmod(0o644)
        with self.assertRaises(ValueError):
            wd.private_view(cfg)
        f.chmod(0o600)
        self.assertEqual(wd.private_view(cfg)["items"][0]["id"],"DEMO-1")
        save((dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=8)).isoformat())
        with self.assertRaises(ValueError):
            wd.private_view(cfg)

    def test_managed_workflow_target(self):
        link=self.path/"alias"
        link.symlink_to(self.path,target_is_directory=True)
        with self.assertRaises(ValueError):
            install.write_once(link/"workflows/new.ts","unsafe")
        install.write_once(self.path/"workflows/new.ts","ok")
        install.write_once(self.path/"workflows/new.ts","ok")
        with self.assertRaises(ValueError):
            install.write_once(self.path/"workflows/new.ts","conflict")

    def test_default_workflows_still_render_v2(self):
        source = install.definition({"Docs": "example"})
        for name in ("wd-portfolio", "wd-assignment", "wd-pulse"):
            self.assertEqual(source.count(f'workflow("{name}",{{version:2,'), 1)

    def test_generation_changes_only_the_three_workflow_versions(self):
        profile = dict(home=str(self.path), workflows=str(self.path / "workflows"),
                       bindings={"Docs": "example"}, model="version:2,", pulse=True)
        _, original = install.verify_definition(profile, required=False)
        for generation in (1, 2, 999999):
            _, rendered = install.verify_definition(dict(profile, workflowGeneration=generation), required=False)
            expected = original
            for name in ("wd-portfolio", "wd-assignment", "wd-pulse"):
                header = f'workflow("{name}",{{version:'
                expected = expected.replace(header + "2,", header + f"{generation}002,")
            self.assertEqual(rendered, expected)

    def test_public_versions_keep_their_own_digits(self):
        source = Path(install.__file__).with_name("wd-portfolio.ts").read_text()
        header = 'workflow("wd-pulse",{version:'
        with patch.object(Path, "read_text", return_value=source.replace(header+"2,", header+"3,")):
            rendered = install.definition({}, generation=1)
            self.assertIn(header+"1003,", rendered)
            self.assertEqual(rendered.count("{version:1002,"), 2)
        for broken in (source.replace(header+"2,", header+"1000,"),
                       source.replace('workflow("wd-pulse"', 'workflow("wd-assignment"')):
            with patch.object(Path, "read_text", return_value=broken):
                with self.assertRaisesRegex(ValueError, "public version"):
                    install.definition({}, generation=1)

    def test_invalid_generation_blocks_submission(self):
        profile = dict(home=str(self.path), workflows=str(self.path / "workflows"),
                       bindings={"Docs": "example"}, allowCliPayloads=True)
        install.write_once(*install.verify_definition(profile, required=False))
        with patch.object(wd, "call") as call:
            for value in (None, True, False, 0, -1, 1.0, "1", [], {}, 1000000):
                with self.subTest(value=value), self.assertRaisesRegex(ValueError, "workflowGeneration"):
                    wd.start(dict(profile, workflowGeneration=value), "wd-pulse", {})
            call.assert_not_called()

    def test_profile_readers_reject_bad_generations_before_use(self):
        profile = self.path / "profile.json"
        for raw, error in [('null', 'workflowGeneration'), ('true', 'workflowGeneration'),
                           ('1, "workflowGeneration": 2', 'Duplicate profile key')]:
            profile.write_text('{"workflowGeneration": ' + raw + '}')
            profile.chmod(0o600)
            for command in ([install.__file__, "--check", profile], [install.__file__, profile],
                            [wd.__file__, "--profile", profile, "pulse"]):
                result = subprocess.run([sys.executable, "-IB", *command], cwd=self.path,
                                        env={"HOME": str(self.path), "PATH": "/usr/bin:/bin"},
                                        text=True, capture_output=True, timeout=10)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_installer_checks_disk_only_and_refuses_replacement(self):
        repo = self.path / "project"
        subprocess.run(["git", "init", "-q", repo], check=True)
        profile = self.path / "profile.json"
        config = dict(home=str(self.path), workflows=str(self.path / "workflows"),
                      projects={"Docs": str(repo)}, bindings={"Docs": "example"},
                      coordinator="Docs", cli=sys.executable)
        profile.write_text(json.dumps(config))
        profile.chmod(0o600)

        def invoke(*args):
            return subprocess.run([sys.executable, "-IB", install.__file__, *args, profile],
                                  cwd=self.path, env={"HOME": str(self.path), "PATH": "/usr/bin:/bin"},
                                  text=True, capture_output=True, timeout=10)

        path = self.path / "workflows/wd-portfolio.ts"
        self.assertIn("not installed", invoke("--check").stdout)
        self.assertFalse(path.exists())
        installed = invoke()
        self.assertEqual(installed.returncode, 0, installed.stderr)
        original = path.read_bytes()
        matched = invoke("--check")
        self.assertIn("matches on disk", matched.stdout)
        for change in (dict(limit=1), dict(workflowGeneration=1)):
            profile.write_text(json.dumps(dict(config, **change)))
            for args in (("--check",), ()):
                conflict = invoke(*args)
                self.assertNotEqual(conflict.returncode, 0)
                self.assertIn("different installed definition", conflict.stderr)
                self.assertEqual(path.read_bytes(), original)
        for result in (installed, matched):
            self.assertIn("Server not checked", result.stdout)
        path.rename(self.path / "saved.ts")
        profile.write_text(json.dumps(dict(config, workflowGeneration=1, limit=1)))
        self.assertIn("not installed", invoke("--check").stdout)
        self.assertFalse(path.exists())
        self.assertEqual(invoke().returncode, 0)
        self.assertEqual(path.read_text().count("{version:1002,"), 3)
        self.assertIn("matches on disk", invoke("--check").stdout)

    def test_scoped_and_payload_free(self):
        reply=dict(threadId="workflow:1",projectId="p",pendingRequestCount=1,
                   link="https://example.org/thread",status="waiting",settled=False)
        answer=subprocess.CompletedProcess([],0,json.dumps(dict(thread=reply,messages=[])))
        with patch.object(observe.subprocess,"run",return_value=answer) as request:
            ids=["workflow:1"]
            self.assertEqual(observe.delegated("t3",ids,{"Other":"q"}),{})
            self.assertTrue(observe.delegated("t3",ids,{"A":"p"})[ids[0]]["waitingForInput"])
            self.assertEqual(request.call_args.args[0][-3:],["--messages","0","--json"])

    def test_start_checks_the_exact_installed_definition(self):
        path = self.path/"workflows/wd-portfolio.ts"
        config = dict(home=str(self.path), workflows=str(path.parent),
                      bindings={"Docs": "example"}, allowCliPayloads=True)
        run = dict(runId="1", status="completed", result=dict(ok=True))
        with patch.object(wd, "call", return_value=dict(run=run)) as call:
            with self.assertRaisesRegex(ValueError, "missing"):
                wd.start(config, "wd-pulse", {})
            install.write_once(path, install.definition(config["bindings"]))
            for change in (dict(limit=3), dict(pulse=True), dict(bindings={"Docs":"other"}),
                           dict(workflowGeneration=1)):
                with self.assertRaisesRegex(ValueError, "different"):
                    wd.start({**config, **change}, "wd-pulse", {})
            call.assert_not_called()
            wd.start(config, "wd-pulse", {})
            call.assert_called_once()
            saved = path.read_text()
            path.write_text(saved + "// drift")
            with self.assertRaisesRegex(ValueError, "different"):
                wd.start(config, "wd-pulse", {})
            self.assertEqual(path.read_text(), saved + "// drift")
            path.unlink()
            other = self.path/"copy.ts"
            other.write_text(saved)
            path.symlink_to(other)
            with self.assertRaisesRegex(ValueError, "symlink"):
                wd.start(config, "wd-pulse", {})
            call.assert_called_once()

    def test_identical_retry_vs_intentional_new_attempt(self):
        run=dict(runId="1",status="completed",result=dict(ok=True))
        with patch.object(install, "verify_definition"), patch.object(wd,"call",return_value=dict(run=run)) as call:
            for attempt in ["","", "confirmed-rejection-2"]:
                wd.start({"allowCliPayloads":True},"wd-portfolio",dict(command={"op":"close"}),attempt)
            a,b,c=[x.args[-1] for x in call.call_args_list]
            self.assertEqual(a,b)
            self.assertNotEqual(b,c)

    def test_worker_cannot_run_coordinator_commands(self):
        profile=self.path/"profile"
        profile.write_text(json.dumps(dict(coordinator="A", home=str(self.path))))
        profile.chmod(0o600)
        with patch.dict(wd.os.environ,{},clear=True), patch.object(wd,"scope",return_value="B"), patch.object(wd,"call") as call:
            for action in ("status","view","snapshot","get","apply","assign","pulse","html","receipt"):
                with patch.object(sys,"argv",["wd.py","--profile",str(profile),action]):
                    with self.assertRaisesRegex(ValueError,"coordinator"):
                        wd.main()
            call.assert_not_called()

    def test_worker_cannot_claim_an_assignment_or_reconciliation(self):
        import io
        profile=self.path/"profile"
        profile.write_text(json.dumps(dict(coordinator="A", home=str(self.path), allowWorkerReports=True)))
        profile.chmod(0o600)
        with patch.dict(wd.os.environ,{"T3CODE_THREAD_ID":"mcp:one"},clear=True), \
             patch.object(wd,"scope",return_value="B"), patch.object(wd.observe,"observe") as observe, \
             patch.object(sys,"argv",["wd.py","--profile",str(profile),"report"]):
            for event in ("assignment-first","reconciled-first"):
                payload=json.dumps(dict(op="report",id="DOC-1",event=event))
                with patch.object(sys,"stdin",io.StringIO(payload)):
                    with self.assertRaisesRegex(ValueError,"reserved"):
                        wd.main()
            observe.assert_not_called()

    def test_location_lookup_from_offline_and_live_views(self):
        import contextlib
        import io
        profile = self.path/"profile"
        view = self.path/"wd-portfolio-view.json"
        record = dict(id="TEAM-1", revision=1)
        profile.write_text(json.dumps(dict(coordinator="A", view=str(view))))
        profile.chmod(0o600)
        view.write_text(json.dumps(dict(version=1, generatedAt=wd.now(), items=[record])))
        view.chmod(0o600)
        place = dict(repo="Docs", component="Guide", scope="Local Git", skill="", path="guide.md")
        (self.path/"wd-roadmap.json").write_text(json.dumps(
            dict(version=1, locations={"TEAM-1":[place]}, categories={"TEAM":"Tools"})))
        facts = {"TEAM-1":[{"summary":"live proof only"}]}
        with patch.object(wd, "select_home"), patch.object(wd, "scope",return_value="A"), \
             patch.object(wd,"records",return_value=({"TEAM-1":record},facts)) as records:
            def read(*args):
                result = io.StringIO()
                with patch.object(sys, "argv", ["wd.py","--profile",str(profile),*args]), \
                        contextlib.redirect_stdout(result):
                    wd.main()
                return json.loads(result.getvalue())
            offline = read("view")["items"][0]
            records.assert_not_called()
            live = read("get","TEAM-1")
            for row in (live, offline):
                self.assertEqual(row["locations"],[place])
                self.assertEqual(row["category"],"Tools")
            self.assertNotIn("evidence", offline)
            self.assertEqual(live["evidence"],facts["TEAM-1"])

            # Optional routing metadata must never block an authoritative re-read.
            for broken in ("[]", "{", '{"version":1,"locations":{"TEAM-1":[{}]}}'):
                (self.path/"wd-roadmap.json").write_text(broken)
                live = read("get","TEAM-1")
                self.assertTrue(live["locationWarnings"])
                self.assertEqual(live["evidence"],facts["TEAM-1"])
                self.assertTrue(read("view")["failures"])
