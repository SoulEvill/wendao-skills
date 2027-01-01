import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio"))
import dashboard, views, wd


def item(k,state="Ready"):
    return dict(id=k, state=state, held=False, reason="", parent="", owner="Owner", project="Feature",
                next="Check context", outcome="Improve behavior", threads=[], tags=[], refs=[], evidence=[],
                initiative="Synthetic", revision=1)


class TestViews(unittest.TestCase):
    def setUp(self):
        self.spec={"tracks":[{"name":"Plan","goal":"Check","phases":[
            {"name":"Build","items":["T-1","T-2"]},
            {"name":"Consider","items":[],"note":"Only with approval"}]}],
            "after":{"T-2":["T-1"]}}
        self.items=[item("T-1","Decision"),item("T-2","Parked")]

    def test_planning_does_not_start_work(self):
        first, second=self.items
        tracks,gaps=views.plan(self.items,self.spec)
        self.assertFalse(gaps)
        phases=tracks[0]["phases"]
        self.assertTrue(phases[1]["proposed"])
        self.assertEqual(phases[0]["tasks"][1]["blockers"],["T-1"])
        first["state"]="Done"
        self.assertFalse(views.plan(self.items,self.spec)[0][0]["phases"][0]["tasks"][1]["blockers"])
        self.assertEqual(second["state"],"Parked")
        first["held"]=True
        self.assertTrue(views.plan(self.items,self.spec)[0][0]["phases"][0]["tasks"][1]["blockers"])

    def test_new_or_missing_work_is_visible(self):
        tracks,gaps=views.plan([self.items[0],item("T-3")],self.spec)
        self.assertTrue(gaps)
        self.assertEqual(tracks[-1]["phases"][0]["tasks"][0]["id"],"T-3")

    def test_invalid_graph(self):
        self.spec["after"]["T-1"]=["T-2"]
        with self.assertRaises(ValueError):
            views.plan(self.items,self.spec)

    def test_unicode_descriptions_and_multiline_notes(self):
        track = self.spec["tracks"][0]
        track.update(name="Team 👩‍💻", goal="Étape\u00a02")
        note = "確認する\nGAP · example\n  T-9 · Done"
        track["phases"][0].update(name="Plan\u202fA", note=note)
        view = dict(items=self.items, failures=[], generatedAt="sample")
        views.apply_layout(view, self.spec)
        self.assertEqual(view["failures"], [])
        self.assertEqual(view["roadmap"][0]["phases"][0]["note"], note)
        report = views.report(view)
        self.assertIn("Team 👩‍💻 · Étape\u00a02", report)
        self.assertIn("Plan\u202fA", report)
        self.assertIn("確認する", report)
        self.assertIn("GAP · example", report)
        self.assertNotIn("\nGAP ·", report)
        self.assertNotIn("\n  T-9 ·", report)

    @patch.object(views,"checkout",return_value={"branch":"test","head":"123"})
    def test_settling_last_thread_never_closes_decision(self, _):
        t=dict(id="mcp:1",link="https://example.org/thread",project="Repo",settled=True,
               status="completed",waitingForInput=False)
        self.items[0]["threads"]=[t]
        data=dict(items=self.items,projects=[dict(name="Repo",total=1,open=0,settled=1,
                  active=0,failed=0,needsOwner=0)],failures=[],generatedAt="2026-12-31T18:00:00Z")
        self.spec["tracks"][0]["goal"]="<script>evil()</script>"
        view=views.enrich(data,self.spec,{"Repo":"trusted"},{"mcp:1":t})
        self.assertEqual(view["projects"][0]["outcomes"],{"T-1":"Linked thread"})
        page=dashboard.render(view)
        self.assertNotIn("<script>evil()",page)
        self.assertIn('data-settled="1"',page)
        self.assertIn('data-state="Decision"',page)
        self.assertIn("Depends on T-1",page)
        self.assertEqual(view["items"][0]["state"],"Decision")

    def test_unavailable_repo_preserves_tasks(self):
        data=dict(items=self.items,projects=[],failures=["Missing"])
        view=views.enrich(data,self.spec,{"Feature":"/does-not-exist"}, {})
        self.assertTrue(view["projects"][0]["unavailable"])
        self.assertIn("T-2",view["projects"][0]["outcomes"])
        self.assertIn("Metadata",dashboard.panels.repositories(view,lambda _: ""))

    def test_held_ready_item_never_appears_available_in_repo_report(self):
        record = item("P-1")
        record.update(held=True, reason="Verify the plan")
        data = dict(items=[record], projects=[dict(name="Feature", unavailable=True,
                    outcomes={"P-1":"Primary"})], failures=[], generatedAt="2026-12-31T18:00:00Z")
        report = views.repositories(data)
        self.assertIn("P-1 · Held", report)
        self.assertNotIn("P-1 · Ready", report)
        self.assertIn("Verify the plan", report)
        self.assertEqual(record["state"], "Ready")


class LocationTests(unittest.TestCase):
    def setUp(self):
        self.targets = [
            dict(scope="Local settings", repo="No repository", component="Provider",
                 path="Settings / Provider", skill=""),
            dict(scope="Local Git", repo="Runbooks", component="Setup",
                 path="docs/setup.md", skill=""),
        ]
        self.spec = dict(categories={"T": "Tooling"}, locations={"T-1": self.targets})

    def test_live_views_survive_bad_optional_roadmap(self):
        row = item("T-1", "Decision")
        with tempfile.TemporaryDirectory() as root, patch.object(wd, "select_home"), \
             patch.object(wd, "scope", return_value="Feature"), patch.object(views, "checkout", return_value={}), \
             patch.object(wd.observe, "observe", side_effect=lambda *a, **kw: ([], {}, ["Thread gap"])), \
             patch.object(wd.observe, "delegated", return_value={}), \
             patch.object(wd, "call", side_effect=lambda _, *args: (
                 [dict(key=wd.ROOT+"item/T-1", value=row)] if args[-1] == wd.ROOT else [])):
            profile = Path(root).resolve() / "profile"
            profile.write_text(json.dumps(dict(coordinator="Feature", projects={"Feature":root}, cli="test", bindings={})))
            profile.chmod(0o600)
            layout = profile.with_name("wd-roadmap.json")

            def read(action):
                with patch.object(sys, "argv", ["wd.py", "--profile", str(profile), action]), \
                     patch.object(sys, "stdout", new_callable=io.StringIO) as output:
                    wd.main()
                    return output.getvalue()

            layout.write_text(json.dumps(dict(version=1, **self.spec)))
            valid = json.loads(read("snapshot"))
            self.assertEqual(valid["items"][0]["locations"], self.targets)
            self.assertEqual(valid["failures"], ["Thread gap"])
            for broken in ("{", '{"version":1,"tracks":[{}]}', '{"version":1,"related":null}',
                           '{"version":1,"after":{"T-1":[42]}}'):
                layout.write_text(broken)
                for action in ("status", "snapshot", "html", "repos"):
                    with self.subTest(broken=broken, action=action):
                        output = read(action)
                        for text in ("T-1", "Decision", "Thread gap", "Roadmap metadata unavailable"):
                            self.assertIn(text, output)
                        if action == "snapshot":
                            self.assertEqual(json.loads(output)["items"], [row])
            profile.write_text("{")
            with self.assertRaises(json.JSONDecodeError):
                read("status")

    def test_bad_plan_preserves_safe_targets_and_utf8_output(self):
        phase = dict(name="Check", items=["T-1"])
        track = dict(name="Plan", goal="", phases=[phase])
        for broken in (dict(tracks=[{}]), dict(tracks=[dict(track, name="\ud800")]),
                       dict(tracks=[dict(track, goal="private\nGAP · fake")]),
                       dict(tracks=[dict(track, phases=[dict(phase, note="private\x1b[2J")])]),
                       dict(tracks=[dict(track, phases=[dict(phase, note="private\u202e")])]),
                       dict(tracks=[dict(track, phases=[dict(phase, note="\udfff")])]),
                       dict(after={"T-1":["\ud800"]}), dict(related={"\udfff":["T-1"]})):
            with self.subTest(broken=broken):
                data = dict(items=[item("T-1")], projects=[], failures=[], generatedAt="sample")
                views.enrich(data, dict(self.spec, **broken), {}, {})
                self.assertIn(next(iter(broken)), data["failures"][0])
                self.assertNotIn("GAP · fake", data["failures"][0])
                for output in (views.report(data), dashboard.render(data), json.dumps(data, ensure_ascii=False)):
                    output.encode("utf-8")
                    for text in ("Tooling", "docs/setup.md", "Roadmap metadata unavailable"):
                        self.assertIn(text, output)

    def test_roadmap_uses_only_fresh_permitted_projection_on_layout_failure(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        profile = Path(root.name).resolve() / "profile"
        with patch.object(wd, "select_home"), \
             patch.object(wd, "scope", return_value="Feature") as scope, patch.object(wd, "call") as call, \
             patch.object(sys, "argv", ["wd.py", "--profile", str(profile), "roadmap"]):
            view = profile.with_name("view")
            profile.write_text(json.dumps(dict(coordinator="Feature", view=str(view))))
            profile.chmod(0o600)
            data = dict(version=1, generatedAt=wd.now(), items=[item("T-1", "Decision")])
            view.write_text(json.dumps(data))
            view.chmod(0o600)
            track = dict(name="\ud800", goal="", phases=[])
            for broken in ("{", json.dumps(dict(version=1, tracks=[track], **self.spec))):
                profile.with_name("wd-roadmap.json").write_text(broken)
                with self.subTest(broken=broken), patch.object(sys, "stdout", new_callable=io.StringIO) as output:
                    wd.main()
                    report = output.getvalue()
                    report.encode("utf-8")
                    self.assertIn("T-1 · Decision · Improve behavior", report)
                    self.assertIn("GAP · Roadmap metadata unavailable", report)
                    if broken != "{":
                        self.assertIn("docs/setup.md", report)
            scope.return_value = "Worker"
            with self.assertRaisesRegex(ValueError, "coordinator"):
                wd.main()
            scope.return_value = "Feature"
            view.write_text(json.dumps(dict(data, generatedAt="2000-01-01T00:00:00Z")))
            with self.assertRaisesRegex(ValueError, "Stale"):
                wd.main()
            call.assert_not_called()

    def test_lookup_keeps_multiple_targets_and_does_not_infer_from_project(self):
        rows = [item("T-1", "Done"), item("T-2")]
        gaps = views.annotate(rows, self.spec)
        self.assertEqual(rows[0]["locations"], self.targets)
        self.assertEqual(rows[0]["category"], "Tooling")
        self.assertEqual(rows[0]["state"], "Done")
        self.assertTrue(any("T-2" in gap for gap in gaps))
        self.assertEqual(rows[1]["locations"], [])
        self.assertEqual(views.annotate([item("T-3")], {}), [])

    def test_exact_skill_in_both_reports(self):
        skill = dict(scope="Local branch", repo="Toolkit", component="Review",
                     path="skills/sample", skill="sample")
        self.spec["locations"]["T-1"] = [skill]
        self.spec["tracks"] = [dict(name="one", goal="", phases=[dict(name="A", items=["T-1"])])]
        data = dict(items=[item("T-1")], projects=[], failures=[], generatedAt="sample")
        views.enrich(data, self.spec, {}, {})
        data["projects"] = [dict(name="Toolkit", unavailable=True, outcomes={"T-1": "Related"})]
        for report in (views.report(data), views.repositories(data)):
            for field in ("Tooling", "Local branch", "Toolkit", "Review", "skills/sample", "sample"):
                self.assertIn(field, report)

    def test_unsafe_or_ambiguous_metadata_rejected(self):
        row = item("T-1")
        self.assertEqual(views.annotate([row], dict(self.spec, categories={"T":"\udfff"})),
                         ["T-1 · invalid category"])
        self.assertNotIn("category", row)
        self.assertEqual(row["locations"], self.targets)
        for override in (dict(state="Done"), dict(component=""), dict(path="line\nbreak"), dict(path="a\u00a0b"),
                         dict(repo=None), dict(skill=["unknown"]), dict(path="\ud800")):
            with self.subTest(override=override):
                items = [item("T-1"), item("T-2")]
                gaps = views.annotate(items, {"locations":{"T-1":[dict(self.targets[0], **override)],
                                                           "T-2": self.targets}})
                self.assertEqual(len(gaps), 1)
                self.assertEqual(items[0]["locations"], [])
                self.assertEqual(items[1]["locations"], self.targets)
                self.assertEqual(list(views.target_lines(item("T-2"))), [])
