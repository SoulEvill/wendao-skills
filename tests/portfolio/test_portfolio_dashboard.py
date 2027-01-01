"""Synthetic snapshot checks for the standalone report."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from html.parser import HTMLParser
import unittest

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio"))
from dashboard import render


def work(key, state="Active", **changes):
    item = dict(id=key, initiative="Field notes", project="Atlas", owner="Rin",
                outcome="Confirm scope", next="Choose a region", state=state,
                held=False, revision=4, tags=["priority"], parent="A-1",
                threads=[], evidence=[], refs=[])
    item.update(changes)
    return item


def thread(link, waiting=False):
    return dict(id="T-1", link=link, status="Paused", settled=False,
                waitingForInput=waiting, project="Atlas")


def snapshot(*items):
    project = dict(name="Atlas", total=7, settled=2, active=4, failed=1, needsOwner=3)
    return dict(generatedAt="2026-12-29T10:15:00Z", projects=[project],
                items=list(items), failures=["Harbor unavailable"])


class Page(HTMLParser):
    def __init__(self, data):
        super().__init__()
        self.html = render(data)
        self.tags = []
        self.content = []
        self.feed(self.html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.content.append(data)

    def attributes(self, name):
        return [attrs for tag, attrs in self.tags if tag == name]


class DashboardTests(unittest.TestCase):
    def test_target_hint_and_full_locations_are_separate_from_evidence(self):
        skill = dict(scope="Public source", repo="SampleRepo", component="Reports",
                     skill="sample-report", path="skills/sample-report/SKILL.md")
        settings = dict(scope="Local settings", repo="No repository", component="Export defaults",
                        skill="", path="Settings > Export & sharing")
        data = snapshot(work("A-2", category="Automation", locations=[skill, settings]))
        task = dict(id="A-2", parent="", blockers=[], after=[])
        phase = dict(name="Plan", reference=False, proposed=False, note="", tasks=[task])
        data["roadmap"] = [dict(name="Atlas", goal="Share reports", phases=[phase])]
        data["projects"][0]["outcomes"] = {"A-2": "Atlas"}
        page = Page(data)
        roadmap, rest = page.html.split('id="repositories"')
        repos, items = rest.split('id="items"')
        item, guide = items.split('id="guide"')
        summary, body = item.split("<summary>")[1].split("</details>")[0].split("</summary>")
        for view in (roadmap, repos, summary):
            self.assertIn("Public source · SampleRepo · sample-report", view)
            self.assertIn("+1 more", view)
            self.assertNotIn(skill["path"], view)
        for text in ("Category", "Automation", "Scope", "Repository", "Component", "Skill",
                     "Path", "Public source", "SampleRepo", "Reports", "sample-report", skill["path"],
                     "Local settings", "No repository", "Export defaults", "No skill",
                     "Settings &gt; Export &amp; sharing", "No evidence recorded"):
            self.assertIn(text, body)
        for text in ("Work areas", "Targets", "Evidence", "local checkout", "remote publication"):
            self.assertIn(text, guide)
        self.assertEqual(page.html.count('href="#' + page.attributes("details")[0]["id"] + '"'), 2)

    def test_non_skill_and_unrecorded_locations(self):
        target = dict(scope="Local branch", repo="SampleRepo", component="Parser", skill="", path="src/p.py")
        page = Page(snapshot(work("A-2", locations=[target]), work("A-3"), work("A-4", locations=[])))
        _, located, legacy, empty = page.html.split("<summary>")
        self.assertIn("Local branch · SampleRepo · Parser", located.split("</summary>")[0])
        self.assertIn("No skill", located)
        for item in (legacy, empty):
            self.assertIn("No locations recorded", item)
            self.assertNotIn("No skill", item)

    def test_location_labels_and_paths_are_inert_text(self):
        attack = '"><img src=x onerror="bad()">'
        target = dict(scope=attack, repo=attack, component=attack, skill=attack, path="file:///tmp/" + attack)
        data = snapshot(work("A-2", category=attack, locations=[target]))
        data["roadmap"] = []
        data["projects"][0]["outcomes"] = {"A-2": "Atlas"}
        page = Page(data)
        self.assertIn(target["path"], page.content)
        self.assertFalse(page.attributes("img"))
        self.assertTrue(all(a["href"].startswith("#") for a in page.attributes("a")))

    def test_owner_queue_is_first_without_duplicating_or_mutating_work(self):
        waiting = thread("https://t3.example/t/1", waiting=True)
        data = snapshot(work("A-2", "Ready", project="Delta"),
                        work("A-3", "Decision", held=True),
                        work("A-4", "Waiting", threads=[waiting]),
                        work("A-5", "Decision", threads=[waiting]))
        before = deepcopy(data)
        page = Page(data)
        self.assertEqual(data, before)
        self.assertEqual([d["data-state"] for d in page.attributes("details")],
                         ["Decision", "Waiting", "Decision", "Ready"])
        queue, rest = page.html.split("Other work")
        self.assertIn("Owner decisions", queue)
        self.assertIn("A-4", queue)
        self.assertIn("A-2", rest)
        summary = queue.split("<summary>")[1].split("</summary>")[0]
        for text in ("Rin", "Choose a region", "Confirm scope", "Decision", "Held"):
            self.assertIn(text, summary)
        self.assertEqual([s["id"] for s in page.attributes("select")], ["project", "state"])
        options = [o["value"] for o in page.attributes("option")]
        for option in ("Delta", "Atlas", "Waiting", "Ready"):
            self.assertIn(option, options)
        self.assertEqual(page.attributes("input")[0]["type"], "search")

    def test_drilldown_health_and_freshness(self):
        urls = ["https://t3.example:8443/t/1?a=1&b=2", "https://proof.example/1",
                "https://[::1]:9443/notes"]
        evidence = dict(id="E-1", summary="Dry run passed", revision=3, link=urls[1])
        data = snapshot(work("A-2", threads=[thread(urls[0])], evidence=[evidence], refs=urls[2:]))
        page = Page(data)
        self.assertEqual(page.attributes("time")[0]["datetime"], data["generatedAt"])
        for text in ("T-1", "Paused", "Dry run passed", "E-1", "r3", "r4", "Parent A-1",
                     "#priority", "Field notes", "Harbor unavailable", "2 of 7 settled",
                     "4 active", "1 failed", "3 need owner"):
            self.assertIn(text, " ".join(page.content))
        links = [a for a in page.attributes("a") if not a["href"].startswith("#")]
        self.assertEqual([a["href"] for a in links], urls)
        for link in links:
            self.assertIn("noreferrer", link["rel"])
            self.assertIn("noopener", link["rel"])

    def test_hostile_fields_stay_text_even_in_options_and_attributes(self):
        attack = '''"><img src=x onerror="bad()"></script><script>bad()</script>&' '''
        item = work(attack, "Decision", project=attack, next=attack, tags=[attack],
                    threads=[dict(thread("https://t3.example/t"), id=attack, status=attack)],
                    evidence=[dict(id=attack, summary=attack, revision=2, link="")])
        data = snapshot(item)
        data.update(generatedAt=attack, failures=[attack])
        data["projects"][0]["name"] = attack
        page = Page(data)
        self.assertIn(attack, page.content)
        self.assertEqual(page.attributes("details")[0]["data-project"], attack)
        self.assertEqual(page.attributes("time")[0]["datetime"], attack)
        self.assertFalse(page.attributes("img"))
        self.assertFalse(any(k.startswith("on") or k == "src" for _, attrs in page.tags for k in attrs))
        self.assertEqual(page.attributes("script"), [{}])
        script = page.html.split("<script>")[1].split("</script>")[0]
        self.assertNotIn("bad()", script)
        digest = b64encode(sha256(script.encode()).digest()).decode()
        policy = next(m["content"] for m in page.attributes("meta") if "http-equiv" in m)
        self.assertIn("default-src 'none'", policy)
        self.assertIn("script-src 'sha256-" + digest + "'", policy)

    def test_invalid_links_never_navigate(self):
        bad = ["javascript:alert(1)", "data:text/html,x", "file:///tmp/test", "//evil.example",
               "http://t3.example", "https:///empty", "https://[broken", "https://x:99999",
               "https://user@elsewhere.example", "https://x%40y", r"https://x\@y",
               'https://x/"onclick="example', "https://x/\npath", "https://x/\x00"]
        item = work("A-2", threads=[thread(url) for url in bad], refs=bad,
                    evidence=[dict(id="E", summary="Check", revision=2, link=url) for url in bad])
        page = Page(snapshot(item))
        self.assertFalse([a for a in page.attributes("a") if not a["href"].startswith("#")])
        self.assertIn("Link unavailable", page.html)

    def test_empty_or_incomplete_coverage(self):
        data = snapshot()
        data["projects"] = []
        page = Page(data)
        self.assertFalse(page.attributes("details"))
        for text in ("No project health available", "Harbor unavailable", "No decisions", "No other items"):
            self.assertIn(text, page.html)
        data = snapshot(work("A-2", "Decision", owner="", next=""))
        data["failures"] = []
        for text in ("Unassigned", "Next action missing", "No linked threads",
                     "No evidence recorded", "No collection failures reported"):
            self.assertIn(text, render(data))
