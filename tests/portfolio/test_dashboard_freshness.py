"""Offline comparisons using synthetic workflow facts and a dated projection."""
from contextlib import chdir, redirect_stdout
from copy import deepcopy
import datetime as dt
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_portfolio_dashboard import Page, snapshot, work
import wd


HEAD = "a" * 40
OTHER = "a" * 39 + "b"
MERGE = "c" * 40
STAMP = "2027-01-02T07:50:04Z"
VIEW = "2027-01-02T07:28:27Z"


def report(summary, revision=4):
    return dict(id="build", revision=revision, summary=summary, link="https://example.org/pr/4",
                at="2027-01-02T07:20:00Z")


def export(*facts, **fields):
    data = snapshot(work("A-2", "Done", evidence=list(facts)))
    data.update(generatedAt=STAMP, **fields)
    before = deepcopy(data)
    page = Page(data)
    if data != before:
        raise AssertionError("Dashboard changed its source")
    return page


class FreshnessTests(unittest.TestCase):
    def test_permitted_legacy_report_remains_inert_and_linked(self):
        summary = "CI passed on " + HEAD + " <img src=x>"
        page = export(report(summary))
        self.assertIn(summary, page.content)
        self.assertFalse(page.attributes("img"))
        self.assertIn("https://example.org/pr/4", [a["href"] for a in page.attributes("a")])
        self.assertEqual(page.attributes("details")[0]["data-state"], "Done")

    def test_source_times_are_compared_at_export(self):
        page = export(viewGeneratedAt=VIEW)
        self.assertEqual([t["datetime"] for t in page.attributes("time")], [STAMP, VIEW])
        self.assertIn("21m 37s older than snapshot", page.html)
        for token in ("fetch(", "setInterval(", "setTimeout(", "XMLHttpRequest", "WebSocket"):
            self.assertNotIn(token, page.html)
        self.assertIn("same time as snapshot", export(viewGeneratedAt="2027-01-02T08:50:04+01:00").html)
        self.assertIn("newer than snapshot", export(viewGeneratedAt="2027-01-02T07:50:05Z").html)

    def test_missing_or_bad_view_timestamp_never_inherits_snapshot_time(self):
        for stamp in (None, [], VIEW[:-1], "<img src=x>", "2027-02-31T07:50:04Z"):
            with self.subTest(stamp=stamp):
                page = export(viewGeneratedAt=stamp)
                self.assertIn("Management view · Unknown", page.html)
                self.assertFalse(page.attributes("img"))

    def test_squash_commit_is_the_install_baseline_only(self):
        fact = report(f"WD-REV1 prHead={HEAD} reviewed={HEAD} ci={HEAD} ciResult=passed "
                      f"tested={HEAD} reported={HEAD} passed={HEAD} squash={MERGE} installed={MERGE}")
        page = export(fact)
        self.assertIn("matches squash merge", page.html)
        self.assertIn("matches PR head", page.html)
        self.assertNotIn("mismatch", page.html.lower())
        self.assertIn(fact["at"], page.html)
        self.assertIn(HEAD, page.content)
        self.assertIn(MERGE, page.content)

    def test_matching_ci_does_not_cover_other_revisions(self):
        fact = report(f"WD-REV1 prHead={HEAD} ci={HEAD} ciResult=passed reviewed={OTHER} "
                      f"tested={OTHER} reported={HEAD} passed={OTHER} squash={MERGE} installed={HEAD}")
        html = export(fact).html
        self.assertIn("Revision mismatch", html.split("</summary>")[0])
        for label in ("Reviewed", "Tested", "Passed"):
            self.assertIn("PR head mismatch", html.split(f"<dt>{label}</dt>")[1].split("</dd>")[0])
        self.assertIn("squash merge mismatch", html)
        self.assertIn("tested revision mismatch", html)

    def test_ci_on_another_commit_and_missing_test_results(self):
        html = export(report(f"WD-REV1 prHead={HEAD} ci={OTHER} ciResult=passed tested={HEAD}")).html
        self.assertIn("PR head mismatch", html.split("<dt>CI</dt>")[1].split("</dd>")[0])
        for label in ("Reviewed", "Reported", "Passed", "Squash merge", "Installed"):
            self.assertIn(f"<dt>{label}</dt><dd>Unknown</dd>", html)

    def test_conflicting_test_evidence_even_without_a_pr_head(self):
        for key in ("tested", "reported", "passed"):
            with self.subTest(key=key):
                html = export(report(f"WD-REV1 ci={HEAD} ciResult=failed {key}={OTHER}")).html
                self.assertIn("CI result failed", html)
                self.assertIn("CI revision mismatch", html)
                self.assertIn("<dt>PR head</dt><dd>Unknown</dd>", html)
        self.assertIn("reported revision mismatch",
                      export(report(f"WD-REV1 reported={HEAD} passed={OTHER}")).html)

    def test_reviewed_revision_without_a_pr_head(self):
        for key in ("ci", "tested", "reported", "passed"):
            with self.subTest(key=key):
                result = " ciResult=passed" if key == "ci" else ""
                html = export(report(f"WD-REV1 reviewed={HEAD} {key}={OTHER}{result}")).html
                self.assertIn("Revision mismatch", html.split("</summary>")[0])
                self.assertIn("reviewed revision mismatch", html)
                self.assertIn("<dt>PR head</dt><dd>Unknown</dd>", html)
        matching = report(f"WD-REV1 reviewed={HEAD} ci={HEAD} ciResult=passed "
                          f"tested={HEAD} reported={HEAD} passed={HEAD} squash={MERGE} installed={MERGE}")
        separate = dict(report(f"WD-REV1 ci={OTHER} ciResult=passed"), id="other")
        self.assertNotIn("mismatch", export(matching, separate).html.lower())

    def test_no_revision_inference_from_legacy_text_or_local_checkout(self):
        data = snapshot(work("A-2", "Done", evidence=[report("CI passed on " + HEAD)]))
        data.update(roadmap=[])
        data["projects"][0].update(head=HEAD, branch="main")
        body = Page(data).html.split("</summary>")[1].split("</details>")[0]
        self.assertIn("Unknown revisions", body)
        self.assertNotIn("matches PR head", body)
        self.assertIn("Unknown revisions", export().html)

    def test_independent_reports_and_old_item_revision(self):
        first = report(f"WD-REV1 prHead={HEAD} squash={MERGE}", revision=3)
        second = dict(report(f"WD-REV1 ci={HEAD} installed={MERGE}"), id="other")
        html = export(second, first).html
        self.assertIn("item revision mismatch", html)
        self.assertNotIn("matches PR head", html)
        self.assertNotIn("matches squash merge", html)
        self.assertIn("CI result unknown", html)

    def test_malformed_or_ambiguous_reports_cannot_claim_a_match(self):
        for fields in (f"prHead={HEAD[:12]}", f"prHead={HEAD} prHead={OTHER}",
                       "prHead=<img src=x>", "ciResult=passed", "ciResult=green", "foo=bar"):
            with self.subTest(fields=fields):
                page = export(report(f"WD-REV1 tested={HEAD} {fields}"))
                self.assertIn("Unknown revisions", page.html)
                self.assertFalse(page.attributes("img"))
                self.assertNotIn("matches PR head", page.html)


class HtmlCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.env = dict(HOME=str(root), TMPDIR=str(root), PATH=wd.os.environ["PATH"], GIT_CONFIG_GLOBAL=wd.os.devnull,
                        GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file")
        subprocess.run(["git", "init", "-q", root], env=self.env, check=True)
        self.profile = root / "profile"
        self.view = root / "wd-portfolio-view.json"
        self.config = dict(home=str(root), coordinator="Atlas", projects={"Atlas": str(root)},
                           bindings={"Atlas": "a"}, cli="unused", view=str(self.view))
        self.projected = dict(version=1, generatedAt=VIEW, items=[dict(id="A-2", outcome="private projection")])
        self.view.write_text(json.dumps(self.projected))
        self.view.chmod(0o600)

    def html(self):
        self.profile.write_text(json.dumps(self.config))
        self.profile.chmod(0o600)
        row = work("A-2")
        fact = dict(report(f"WD-REV1 prHead={HEAD} ci={OTHER}"), item="A-2", thread="")
        entries = [dict(key=wd.ROOT+"item/A-2", value=row), dict(key=wd.ROOT+"fact/A-2/build", value=fact)]
        output = io.StringIO()
        with chdir(self.profile.parent), patch.dict(wd.os.environ, self.env, clear=True), \
             patch.object(sys, "argv", ["wd.py", "--profile", str(self.profile), "html"]), \
             patch.object(wd, "call", side_effect=[entries, []]), \
             patch.object(wd.observe, "observe", return_value=([], {}, [])), \
             patch.object(wd.observe, "delegated", return_value={}), \
             patch.object(wd, "dt", wraps=dt) as clock, redirect_stdout(output):
            clock.datetime.fromisoformat = dt.datetime.fromisoformat
            clock.datetime.now.return_value = dt.datetime.fromisoformat(STAMP)
            wd.main()
        return output.getvalue()

    def test_html_joins_only_the_private_timestamp_to_host_evidence(self):
        html = self.html()
        for expected in (VIEW, "2027-01-02T07:50:04.000Z", "21m 37s older than snapshot",
                         "PR head mismatch", "Confirm scope"):
            self.assertIn(expected, html)
        self.assertNotIn("private projection", html)

    def test_html_requires_an_unambiguous_view_time(self):
        for offset in ("+00:60", "-00:60", "+24:00"):
            with self.subTest(offset=offset):
                self.view.write_text(json.dumps(dict(self.projected, generatedAt=VIEW[:-1] + offset)))
                self.assertIn("Management view · Unknown", self.html())
        for key in ("generatedAt", r"generated\u0041t"):
            with self.subTest(duplicate=key):
                self.view.write_text('{"' + key + '":"' + STAMP + '",' + json.dumps(self.projected)[1:])
                self.assertIn("Management view · Unknown", self.html())

    def test_html_preserves_valid_offsets(self):
        for stamp in ("2027-01-02T12:58:27+05:30", "2027-01-01T23:28:27-08:00"):
            with self.subTest(stamp=stamp):
                self.view.write_text(json.dumps(dict(self.projected, generatedAt=stamp)))
                html = self.html()
                self.assertIn(stamp, html)
                self.assertIn("21m 37s older than snapshot", html)

    def test_html_requires_unique_workflow_item_ids(self):
        def export_ids(*ids):
            rows = [dict(id=key) for key in ids]
            self.view.write_text(json.dumps(dict(self.projected, items=rows)))
            return self.html()

        longest = "A" + "B" * 30 + "-12345678901"
        self.assertIn(VIEW, export_ids("A-2", "DOC-V2-3", longest))
        for invalid in ("A-2", True, 1, {"key": "A-3"}, ["A-3"], " ", " A-3", "A-3\n",
                        "bad", "a-3", "A-0", "A-03", "A" + longest, longest + "2"):
            with self.subTest(invalid=invalid):
                html = export_ids("A-2", invalid)
                self.assertIn("Management view · Unknown", html)
                self.assertNotIn(VIEW, html)
                self.assertIn("Confirm scope", html)

    def test_missing_unsafe_stale_or_invalid_projection_preserves_export(self):
        def check():
            html = self.html()
            self.assertIn("Management view · Unknown", html)
            self.assertIn("Confirm scope", html)
            self.assertNotIn(VIEW, html)
            self.assertNotIn(str(self.view), html)
        self.view.chmod(0o644)
        check()
        self.view.chmod(0o600)
        for data in ("{", dict(self.projected, generatedAt="2000-01-01T00:00:00Z"),
                     dict(self.projected, items="broken"), dict(self.projected, version=True),
                     dict(self.projected, generatedAt=None), dict(self.projected, items=[])):
            self.view.write_text(data if isinstance(data, str) else json.dumps(data))
            check()
        self.view.write_text(json.dumps(self.projected))
        other = self.view.rename(self.view.with_name("other"))
        check()
        self.view.symlink_to(other)
        check()
        del self.config["view"]
        check()

    def test_worker_denied_before_projection_or_snapshot_read(self):
        self.config["coordinator"] = "Other"
        with patch.object(wd.install, "read_profile", wraps=wd.install.read_profile) as read, \
             patch.object(wd, "snapshot") as collect:
            with self.assertRaisesRegex(ValueError, "coordinator"):
                self.html()
            read.assert_called_once_with(self.profile)
            collect.assert_not_called()
