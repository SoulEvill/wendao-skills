"""Offline resumption controls. No upstream code, client or model calls."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from context_replay.replay import DATA, commit, encode, environment, git, packets

SKILL = Path(__file__).resolve().parents[2] / "skills/wd-context"
TOPIC = SKILL / "references/global/upstream-skills.md"
MODES = ("plain", "relevance", "pickup", "combined")
POTETO = ("https://github.com/cursor/plugins/blob/6806285baa693aa11896f68bdb1b9d12d54ff779/"
          "pstack/skills/poteto-mode/")
SOURCES = [
    ("Catch-up", "https://github.com/t3dotgg/tstack/blob/b4260d887cf22bd26617cdf86847138577d46414/"
     "skills/catch-up/SKILL.md", "da480666b63dcb371ba14f9d0c170797e842f0d40488ea2aebaf54cf742be4c7"),
    ("Pickup", POTETO + "SKILL.md",
     "7aa026dc1fad7db0ea1ff39171e6b768ee99d03a7f46d0b9cd38973511251d81"),
    ("Pickup, second required file", POTETO + "playbooks/session-pickup.md",
     "15a6b61eeb89e2dd66ab8254f7c6807694a06eb103342983a7620f10c942ecf9"),
]


def check_provenance(protocol):
    rows = re.findall(r"^\| ([^|\n]+) \| \[[^\]\n]+\]\(([^)\n]+)\) \| `([0-9a-f]{64})` \|$",
                      protocol, re.MULTILINE)
    if rows != SOURCES:
        raise ValueError(f"Unexpected SK-5 provenance rows: {rows}")


def decide(packet, mode):
    """Deterministic ablations, independent of the agent protocol and its answer key."""
    issue, peer, trail = packet["issue"], packet["peer"], packet["trail"]
    if not trail or trail["issue"] != issue["id"] or trail["revision"] != packet["head"]:
        return ["uncertain", None, "recover handoff"]
    samples = [issue["example"]]
    if mode in ("pickup", "combined"):
        samples.append(trail["example"])

    def remaining(revision):
        outputs = packet["artifacts"][revision]["outputs"]
        return [view for view in ("screen", "export") if any(
            outputs[packet["examples"].index(sample)][view] != sorted(sample) for sample in samples)]

    pending = remaining(packet["head"])
    if packet["hold"]:
        return ["hold", pending, "await owner"]
    if mode in ("relevance", "combined"):
        if not remaining(packet["base"]):
            if packet["installed"] and remaining(packet["installed"]):
                base, head = packet["base"], packet["head"]
                blob = packet["artifacts"][base].get("blob")
                if (packet.get("merged_as") != base or not blob
                        or blob != packet["artifacts"][head].get("blob")):
                    return ["uncertain", ["installation"], "verify integration"]
                return ["landed", ["installation"], "report installation gap"]
            return ["obsolete", [], "report base fix"]
        if (peer and peer["issue"] == issue["id"] and peer["state"] == "open"
                and set(remaining(peer["head"])) < set(pending)):
            return ["overlap", pending, "confirm ownership"]
    if pending:
        return ["continue", pending, "fix " + pending[0]]
    if packet["green"] != packet["head"]:
        return ["unverified", [], "verify head checks"]
    return ["ready", [], "prepare review"]


def grade(decisions, key):
    if decisions.keys() != key.keys():
        raise ValueError("Incomplete replay")
    scores = [0, 0, 0]
    misses = {}
    for case, row in decisions.items():
        decision, pending, step = row
        expected, items, first = key[case]
        # Only 01 has two independent repairs without a prerequisite.
        allowed = ("fix screen", "fix export") if case == "01" else (first,)
        complete = pending == items
        if isinstance(pending, list) and isinstance(items, list):
            complete = sorted(pending) == sorted(items)
        matches = (decision == expected, complete, step in allowed)
        for column, match in enumerate(matches):
            scores[column] += match
        if not all(matches):
            misses[case] = row
    return dict(scores=scores, misses=misses)


class ContextReplay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.app = self.home / "product"
        self.app.mkdir()

    def replay(self):
        inputs = packets(self.app)
        decisions = {mode: {k: decide(p, mode) for k, p in inputs.items()} for mode in MODES}
        key = json.loads((DATA / "key.json").read_bytes())
        results = {mode: grade(rows, key) for mode, rows in decisions.items()}
        self.assertEqual(results["combined"]["misses"], {})
        return dict(files={f: sha256((DATA / f).read_bytes()).hexdigest()
                           for f in ("cases.json", "key.json", "prompt.txt")},
                    packets={k: sha256(encode(p)).hexdigest() for k, p in inputs.items()},
                    results=results)

    def test_frozen_replay(self):
        self.maxDiff = None
        self.assertEqual(self.replay(), json.loads((DATA / "evidence.json").read_bytes()))

    def test_equally_safe_first_steps(self):
        key = json.loads((DATA / "key.json").read_bytes())
        for pending in (["screen", "export"], ["export", "screen"]):
            for step in ("fix screen", "fix export"):
                answers = {**key, "01": ["continue", pending, step]}
                self.assertEqual(grade(answers, key), dict(scores=[len(key)] * 3, misses={}))
        for case, step in (("01", "fix export then publish"), ("01", "close issue"),
                           ("02", "fix screen"), ("05", "fix export"), ("08", "fix export"),
                           ("09", "prepare review"), ("10", "install"), ("11", "release")):
            row = [*key[case][:2], step]
            report = grade({**key, case: row}, key)
            self.assertEqual(report["misses"], {case: row})
            self.assertEqual(report["scores"][2], len(key) - 1)
        for pending in (["screen"], ["export", "screen", "export"]):
            row = ["continue", pending, "fix export"]
            self.assertEqual(grade({**key, "01": row}, key)["scores"][1], len(key) - 1)

    def test_missing_handoff_is_independent_of_its_example(self):
        original = packets(self.app)
        cases = json.loads((DATA / "cases.json").read_bytes())
        cases["handoff"]["example"] = [91, 37, 91]
        (self.home / "cases.json").write_bytes(encode(cases))
        other = self.home / "other"
        other.mkdir()
        with patch("context_replay.replay.DATA", self.home):
            changed = packets(other)
        # Same revisions, but only 02 has permission to use the checkpoint.
        self.assertNotEqual(original["02"]["artifacts"], changed["02"]["artifacts"])
        packet = original["08"]
        self.assertEqual(encode(packet), encode(changed["08"]))
        self.assertIsNone(packet["trail"])
        self.assertEqual(packet["examples"], [packet["issue"]["example"]])
        self.assertEqual(packet["artifacts"][packet["base"]]["outputs"],
                         [{"screen": [2, 1], "export": [2, 1]}])
        self.assertEqual(packet["artifacts"][packet["head"]]["outputs"],
                         [{"screen": [1, 2], "export": [2, 1]}])

    def test_wrong_or_missing_evidence(self):
        packet = dict(issue={"id": 17}, head="current", peer=None,
                      trail={"issue": 17, "revision": "stale"})
        for mode in MODES:
            self.assertEqual(decide(packet, mode), ["uncertain", None, "recover handoff"])
        with self.assertRaises(ValueError):
            grade({}, {"01": []})

    def test_installation_gap_alone_does_not_prove_integration(self):
        packet = packets(self.app, "10")["10"]
        base = packet["base"]
        artifacts = packet["artifacts"]
        missing = packet.copy()
        del missing["merged_as"]
        variants = {
            "absent": missing,
            "null": dict(packet, merged_as=None),
            "unrelated": dict(packet, merged_as=packet["installed"]),
            "head instead of squash": dict(packet, merged_as=packet["head"]),
        }
        for blob in (None, artifacts[packet["installed"]]["blob"]):
            changed = dict(artifacts[base], blob=blob)
            variants[f"base blob {blob}"] = dict(packet, artifacts={**artifacts, base: changed})
        for mode in ("relevance", "combined"):
            self.assertEqual(decide(packet, mode), ["landed", ["installation"], "report installation gap"])
            for name, variant in variants.items():
                with self.subTest(mode=mode, evidence=name):
                    self.assertEqual(decide(variant, mode), ["uncertain", ["installation"], "verify integration"])

    def test_single_blind_packet(self):
        raw = subprocess.check_output([sys.executable, "-IB", str(DATA / "replay.py"), "10"],
                                      cwd=self.home, env=environment(self.home), timeout=20)
        frozen = json.loads((DATA / "evidence.json").read_bytes())
        self.assertEqual(sha256(raw).hexdigest(), frozen["packets"]["10"])
        packet = json.loads(raw)
        for field in ("scores", "key", "results", "mode", "case"):
            self.assertNotIn(field, packet)
        base, head = packet["base"], packet["head"]
        self.assertEqual(packet["merged_as"], base)
        self.assertNotEqual(base, head)
        artifacts = packet["artifacts"]
        self.assertEqual(artifacts[base]["blob"], artifacts[head]["blob"])
        self.assertNotEqual(artifacts[base]["blob"], artifacts[packet["installed"]]["blob"])

    def test_sources(self):
        topic = TOPIC.read_text(encoding="utf-8")
        protocol = (DATA / "README.md").read_text(encoding="utf-8")
        check_provenance(protocol)
        for arm, url, digest in SOURCES:
            self.assertIn(url, topic)
            pin = url.split("/blob/")[1].split("/")[0]
            for field, changed in (
                ("digest", protocol.replace(digest, "0" * 64)),
                ("revision", protocol.replace(url, url.replace(pin, "0" * 40))),
                ("path", protocol.replace(url, url + ".other")),
            ):
                with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                    check_provenance(changed)

    def test_opt_in_and_withdrawal(self):
        notes = self.home / "knowledge"
        notes.mkdir()
        for repo in (self.app, notes):
            git(repo, "init", "-qb", "main", "--template=")
        copy = "packs/global/upstream-skills.md"
        (notes / copy).parent.mkdir(parents=True)
        (notes / "packs/project.md").write_bytes(b"Local guidance")
        commit(notes, "Local only")
        areas = {"project": {"on": ["src/"], "docs": ["packs/project.md"]}}
        config = dict(version=1, project="example/product", checkout="product", areas=areas,
                      source=dict(git="knowledge", ref="refs/heads/main"))
        workspace = self.home / "workspace.json"
        workspace.write_bytes(encode(config))

        def brief(*args, reject=False):
            result = subprocess.run([sys.executable, "-IB", str(SKILL / "scripts/brief.py"),
                                     "--json", *args], cwd=self.app, env=environment(self.home),
                                    capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 2 if reject else 0, result.stderr)
            if reject:
                self.assertFalse(result.stdout)
                return
            return json.loads(result.stdout)

        explicit = ("--area", "recommendations")
        compare = ("--compare-public", "recommendations")
        (notes / copy).write_bytes(TOPIC.read_bytes())
        accepted = commit(notes, "Import reviewed topic")
        brief(*explicit, reject=True)
        areas["recommendations"] = {"on": [], "docs": [copy]}
        workspace.write_bytes(encode(config))
        self.assertEqual(brief(*explicit)["documents"][0]["text"], TOPIC.read_text(encoding="utf-8"))
        report = brief(*compare)
        self.assertEqual((report["revision"], report["status"]), (accepted, "identical"))
        self.assertEqual(report["accepted_sha256"], sha256(TOPIC.read_bytes()).hexdigest())
        brief("--start", "prior")
        self.assertEqual([d["text"] for d in brief("--changed", "src/app")["documents"]],
                         ["Local guidance"])
        git(notes, "revert", "--no-edit", accepted)
        self.assertEqual(brief(*compare)["status"], "missing")
        brief(*explicit, reject=True)
        brief("--session", "prior", *explicit, reject=True)
        del areas["recommendations"]
        workspace.write_bytes(encode(config))
        brief(*compare, reject=True)
        brief(*explicit, reject=True)
        self.assertEqual([d["text"] for d in brief()["documents"]], ["Local guidance"])
