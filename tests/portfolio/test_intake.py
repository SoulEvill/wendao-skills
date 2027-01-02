"""Synthetic CLI checks for offline portfolio intake."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio" / "intake.py"
CANDIDATE = {"project": "Docs", "outcome": "Publish API examples", "id": "DOC-2"}
ITEM = dict(id="DOC-1", project="Docs", outcome="Check release notes", state="Active", held=False)


def snapshot(*rows):
    return dict(generatedAt="2026-12-01T13:00:00.000Z", projects=[{"name": "Docs"}, {"name": "Web"}],
                failures=[], items=list(rows or [ITEM]))


def encode(data):
    return data if isinstance(data, bytes) else json.dumps(data).encode()


class Intake(unittest.TestCase):
    def check(self, code, candidate=CANDIDATE, view=None, aliases=None, extra=()):
        with tempfile.TemporaryDirectory() as folder:
            files = {"snapshot.json": encode(snapshot() if view is None else view)}
            args = ["--snapshot", "snapshot.json"]
            if aliases is not None:
                files["aliases.json"] = encode(aliases)
                args += ["--aliases", "aliases.json"]
            root = Path(folder)
            for name, data in files.items():
                (root / name).write_bytes(data)
            result = subprocess.run([sys.executable, "-IB", SCRIPT, *args, *extra],
                                    input=encode(candidate), cwd=root, capture_output=True, timeout=5)
            self.assertEqual({p.name: p.read_bytes() for p in root.iterdir()}, files)
        self.assertEqual(result.returncode, code, result)
        if code == 2:
            self.assertFalse(result.stdout)
            self.assertIn(b"error:", result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
            return
        report = json.loads(result.stdout)
        self.assertIs(report["authorized"], False)
        return report

    def test_existing_id_blocks_even_if_renamed_elsewhere(self):
        report = self.check(1, dict(CANDIDATE, id="DOC-1", project="Web"))
        self.assertEqual(report["matches"], [dict(id="DOC-1", project="Docs", state="Active",
                                                   held=False, reasons=["id"])])
        self.assertEqual(report["decision"], "stop")

    def test_distinct_candidate_for_canonical_project(self):
        report = self.check(0)
        self.assertEqual(report["project"], "Docs")
        self.assertEqual(report["matches"], [])
        self.assertEqual(report["decision"], "review")

    def test_unique_alias_only_selects_a_registered_name(self):
        report = self.check(0, {"project": "  Help   Center ", "outcome": "New samples"},
                            aliases={"Docs": ["help center", "HELP CENTER"]})
        self.assertEqual(report["project"], "Docs")
        self.assertEqual(report["decision"], "review")
        self.check(2, aliases={"Unknown": ["Docs"]})
        self.check(2, dict(CANDIDATE, aliases={"Docs": ["Web"]}))

    def test_ambiguous_alias_or_canonical_collision_never_picks_a_winner(self):
        cases = [
            ("Guide", {"Docs": ["Guide"], "Web": ["ＧＵＩＤＥ"]}, snapshot()),
            ("Docs", {"Web": ["docs"]}, snapshot()),
            ("Docs", {}, dict(snapshot(), projects=[{"name": "Docs"}, {"name": "DOCS"}])),
        ]
        for name, aliases, view in cases:
            with self.subTest(name=name, aliases=aliases):
                report = self.check(1, dict(CANDIDATE, project=name), view, aliases)
                self.assertIsNone(report["project"])
                self.assertEqual(report["routing"], "ambiguous")
                self.assertEqual(len(report["choices"]), 2)

    def test_unknown_project_does_not_hide_matches_or_infer_a_route(self):
        for name in ("Doc", "D-ocs", "/tmp/Docs"):
            report = self.check(1, dict(CANDIDATE, project=name, id="DOC-1"))
            self.assertEqual(report["routing"], "unknown")
            self.assertIsNone(report["project"])
            self.assertEqual(report["matches"][0]["id"], "DOC-1")

    def test_title_comparison_includes_held_done_and_parked_across_projects(self):
        view = snapshot(dict(ITEM, held=True), dict(ITEM, id="WEB-2", project="Web", state="Done",
                        outcome="Check the release notes"), dict(ITEM, id="DOC-3", state="Parked",
                        outcome="Release notes check"))
        report = self.check(1, dict(CANDIDATE, outcome="  CHECK_RELEASE  Notes！"), view)
        self.assertEqual([(m["id"], m["state"], m["held"], m["reasons"]) for m in report["matches"]],
                         [("DOC-1", "Active", True, ["title"]), ("WEB-2", "Done", False, ["similar"]),
                          ("DOC-3", "Parked", False, ["similar"])])

    def test_id_and_title_evidence_do_not_override_one_another(self):
        view = snapshot(ITEM, dict(ITEM, id="DOC-2", outcome="Rebuild site"))
        report = self.check(1, dict(CANDIDATE, outcome="CheckReleaseNotes"), view)
        self.assertEqual([m["reasons"] for m in report["matches"]], [["title"], ["id"]])
        report = self.check(1, dict(CANDIDATE, id="DOC-1", outcome=ITEM["outcome"]))
        self.assertEqual(report["matches"][0]["reasons"], ["id", "title"])

    def test_gaps_block_even_with_a_distinct_outcome(self):
        for view in (dict(snapshot(), failures=["Private failure"]),
                     dict(snapshot(), projects=[{"name": "Docs", "unavailable": True}])):
            report = self.check(1, view=view)
            self.assertTrue(report["incomplete"])
            self.assertNotIn("Private failure", str(report))

    def test_similarity_threshold_is_inclusive(self):
        view = snapshot(dict(ITEM, outcome="Check release"))
        report = self.check(1, dict(CANDIDATE, outcome="Check release notes"), view)
        self.assertEqual(report["matches"][0]["reasons"], ["similar"])
        self.check(0, dict(CANDIDATE, outcome="Check release signing keys"), view)

    def test_bounded_inputs_and_strict_json(self):
        self.check(2, view=encode(snapshot()) + b" " * (8 * 1024 * 1024))
        self.check(2, aliases=b"{}" + b" " * 32768)
        self.check(2, view=b'{"extra":NaN,' + encode(snapshot())[1:])
        self.check(2, view=b'{"items":[],' + encode(snapshot())[1:])

    def test_invalid_evidence_stops_before_output(self):
        for view in (snapshot(ITEM, ITEM), dict(snapshot(), failures=None), dict(snapshot(), items=[]),
                     dict(snapshot(), generatedAt="unknown"), dict(snapshot(), projects=[]),
                     dict(snapshot(), projects=[{"name": "Docs"}] * 2), snapshot(dict(ITEM, held=0)),
                     snapshot(dict(ITEM, state="Closed")), snapshot(dict(ITEM, id="DOC-01")),
                     snapshot(ITEM, dict(ITEM, id="WEB-1", outcome=None))):
            with self.subTest(view=view):
                self.check(2, view=view)
        for candidate in (dict(CANDIDATE, id="doc-1"), dict(CANDIDATE, id=None),
                          dict(CANDIDATE, project="Docs\nWeb"), dict(CANDIDATE, outcome="..."),
                          dict(CANDIDATE, op="create"), b'{"project":"Docs","project":"Web"}',
                          b"{}" + b" " * 32768, b"\xff"):
            with self.subTest(candidate=str(candidate)[:80]):
                self.check(2, candidate)
        self.check(2, aliases={"Docs": "guide"})
        self.check(2, aliases=b'{"Docs":[],"Docs":[]}')
        self.check(2, extra=["--snapshot", "snapshot.json"])

    def test_help(self):
        result = subprocess.run([sys.executable, "-IB", SCRIPT, "--help"], capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0)
        self.assertIn(b"uv run --offline", result.stdout)
