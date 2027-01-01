"""Print one synthetic PR review input with optional verified contract evidence."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from make_fixtures import generate, git, write_files

SKILLS = Path(__file__).resolve().parents[2] / "skills"
SOURCE = "integration/orders.py"
DOC = "packs/orders.md"
PROJECT = "example/orders"
CONDITIONS = ("checkout", "flat", "nested")


def environment(home):
    return dict(PATH=os.environ["PATH"], HOME=str(home), GIT_CONFIG_NOSYSTEM="1",
                GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
                GIT_TERMINAL_PROMPT="0", PYTHONUTF8="1")


def run(app, *args, data=None):
    return subprocess.run([sys.executable, "-IBS", *args], cwd=app,
                          env=environment(app.parent), capture_output=True, timeout=20,
                          text=True, input=json.dumps(data) if data is not None else "")


def checked(app, *args, data=None):
    result = run(app, *args, data=data)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


class ContractReview:
    """Keep both sessions alive so a stale or substituted contract can be tested."""

    def __init__(self, root, skills=SKILLS):
        self.reader = skills / "wd-project-context/scripts/brief.py"
        self.workspace = skills / "wd-workspace/scripts/workspace.py"
        with patch.dict(os.environ, environment(root), clear=True):
            cases = generate(root / "cases")["cases"]
            case, = (c for c in cases if c["id"] == "provider-envelope")
            self.app = app = Path(case["repo"])
            self.common = dict(project=PROJECT, base=case["base"], head=case["head"],
                               checkout={p: (app / p).read_text(encoding="utf-8")
                                         for p in git(app, "ls-files").splitlines()},
                               diff=git(app, "diff", case["base"], case["head"]))
            notes = app.parent / "notes"
            notes.mkdir()
            git(notes, "init", "-qb", "main")
            write_files(notes, {"work/plan.md": "WRITER_ONLY", "packs/display.md": "OTHER_AREA"})
            spec = dict(version=1, project=PROJECT, checkout=app.name,
                        source=dict(git=notes.name, ref="refs/heads/main"),
                        areas=dict(project=dict(on=[SOURCE], docs=[DOC]),
                                   display=dict(on=["ui/"], docs=["packs/display.md"])),
                        tasks=dict(plan="work/plan.md"))
            raw = json.dumps(spec).encode()
            (app.parent / "workspace.json").write_bytes(raw)
            self.digest = sha256(raw).hexdigest()
            self.pins = []
            for i, selector in enumerate(("items", "data.items")):
                text = f"Orders v3. An array of order objects is required at {selector}.\n"
                write_files(notes, {DOC: text})
                git(notes, "add", ".")
                git(notes, "commit", "-qm", "Record response contract")
                session = f"review-{i}"
                revision = git(notes, "rev-parse", "HEAD")
                checked(app, self.reader, "--json", "--expect-map", self.digest,
                        "--start", session, "--task", "plan")
                self.pins.append((session, revision, text))

    def read(self, i, *extra):
        return checked(self.app, self.reader, "--json", "--expect-map", self.digest,
                       "--session", self.pins[i][0], "--changed", SOURCE, *extra)

    def gate(self, i):
        session, revision, _ = self.pins[i]
        return [self.workspace, "review", "--project", PROJECT,
                "--base", self.common["base"], "--head", self.common["head"],
                "--expect-map", self.digest, "--session", session, "--revision", revision, "--emit"]

    def packets(self):
        # Read both after the contract moves. The older session must retain its own proof.
        results = [self.common]
        for i, (session, revision, text) in enumerate(self.pins):
            packet = self.read(i)
            proof = checked(self.app, *self.gate(i), data=packet)
            if not (proof["verified"] is True and proof["knowledge"] == revision
                    and proof["changed"] == [SOURCE] and proof["documents"] == [DOC]
                    and proof["evidence"] == packet and packet["session"] == session
                    and packet["revision"] == revision
                    and [(d["path"], d["text"]) for d in packet["documents"]] == [(DOC, text)]):
                raise RuntimeError("Review packet does not match the synthetic contract")
            results.append(dict(self.common, evidence=packet))
        return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--condition", choices=CONDITIONS, required=True)
    parser.add_argument("--skills", type=Path, default=SKILLS,
                        help="Trusted directory containing wd-workspace and wd-project-context")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        fixture = ContractReview(Path(tmp).resolve(), args.skills.resolve(strict=True))
        print(json.dumps(fixture.packets()[CONDITIONS.index(args.condition)], indent=2))
