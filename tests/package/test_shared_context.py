"""Two separately governed Git remotes consume one opt-in support pointer."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
BRIEF = ROOT / "skills/wd-context/scripts/brief.py"
GLOBAL = BRIEF.parents[1] / "references/global"
SUPPORT = "packs/global/support.md"
POLICY = "packs/policy/support.md"
FINDINGS = "packs/global/upstream-skills.md"


def git(directory, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", *args], cwd=directory, text=True,
        env={**os.environ, "GIT_ALLOW_PROTOCOL": "file", "GIT_CONFIG_NOSYSTEM": "1",
             "GIT_CONFIG_GLOBAL": os.devnull}, stderr=subprocess.PIPE
    ).strip()


class SharedContext(unittest.TestCase):
    def test_global_guidance_ships_inside_context_only(self):
        self.assertFalse((ROOT / "packs/global").exists())
        skill = (BRIEF.parents[1] / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("(references/global/README.md)", skill)
        index = (GLOBAL / "README.md").read_text(encoding="utf-8")
        for topic in ("support.md", "upstream-skills.md"):
            self.assertIn(f"({topic})", index)
            self.assertTrue((GLOBAL / topic).is_file())

    def test_two_clean_clones_and_a_local_rollback(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            for name in ("west", "east"):
                home = root / name
                home.mkdir()
                git(home, "init", "--bare", "-b", "main", "remote.git")
                git(home, "init", "-b", "main", "author")
                author = home / "author"
                files = {SUPPORT: (GLOBAL / "support.md").read_text(encoding="utf-8"),
                         POLICY: f"{name} private policy. No outbound permission.",
                         "packs/project/readme.md": "ordinary review",
                         "work/note.md": "writer only"}
                # One receiver adopts the optional notes. Its peer has only support.
                if name == "west":
                    files[FINDINGS] = (GLOBAL / "upstream-skills.md").read_text(encoding="utf-8")
                for filename, text in files.items():
                    dest = author / filename
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(text, encoding="utf-8")
                git(author, "add", "packs")
                git(author, "commit", "-m", "Approved guidance")
                git(author, "push", "../remote.git", "main")
                git(home, "clone", "--no-local", "remote.git", "knowledge")
                self.assertFalse((home / "knowledge/work/note.md").exists())
                git(home, "init", "-b", "main", "product")
                cfg = {"version": 1, "checkout": "product", "project": name + "/product",
                       "source": {"git": "knowledge", "ref": "refs/heads/main"},
                       "areas": {"project": {"on": ["src/"], "docs": ["packs/project/readme.md"]},
                                 "support": {"on": [], "docs": [POLICY, SUPPORT]}}}
                if name == "west":
                    cfg["areas"]["recommendations"] = {"on": [], "docs": [FINDINGS]}
                path = home / "workspace.json"
                path.write_text(json.dumps(cfg), encoding="utf-8")

                # Exercise registration as well as the reader. An explicit area has no path triggers.
                check = subprocess.run(
                    [sys.executable, "-IB", str(ROOT / "skills/wd-workspace/scripts/workspace.py"),
                     "check", "--repo", str(home / "product"), "--project", cfg["project"]],
                    env={k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "CONTEXT_"))},
                    text=True, capture_output=True)
                self.assertEqual(check.returncode, 0, check.stderr)

                def read(*args, reject=False):
                    env = {k: v for k, v in os.environ.items()
                           if not k.startswith(("CONTEXT_", "GIT_"))}
                    result = subprocess.run([sys.executable, "-IB", str(BRIEF), "--json", *args],
                                            cwd=home/"product", env=env, text=True, capture_output=True)
                    self.assertEqual(result.returncode, 2 if reject else 0, result.stderr)
                    if reject:
                        self.assertEqual(result.stdout, "")
                        return
                    return json.loads(result.stdout)

                for opts in ((), ("--changed", "src/code.py")):
                    self.assertEqual([d["text"] for d in read(*opts)["documents"]], ["ordinary review"])
                read("--start", "same-name")
                selected = read("--session", "same-name", "--area", "support")
                self.assertEqual([d["text"] for d in selected["documents"]], [files[POLICY], files[SUPPORT]])
                if name == "west":
                    recommendations = read("--area", "recommendations")["documents"]
                    self.assertEqual([d["text"] for d in recommendations], [files[FINDINGS]])
                else:
                    read("--area", "recommendations", reject=True)
                read("--area", "unregistered", reject=True)
                for opt in ("--changed", "--task", "--start"):
                    read("--area", "support", opt, "other", reject=True)
                read("--area", "support", "--resume", reject=True)
                if name == "west":
                    (author / SUPPORT).write_text("new pointer", encoding="utf-8")
                    git(author, "commit", "-am", "Update pointer")
                    git(author, "push", "../remote.git", "main")
                    clone = home / "knowledge"
                    git(clone, "pull", "--ff-only")
                    self.assertEqual(read("--area", "support")["documents"][1]["text"], "new pointer")
                    read("--session", "same-name", "--area", "support", reject=True)
                    read("--revision", selected["revision"], "--area", "support", reject=True)
                    self.assertEqual(read("--session", "same-name")["revision"], selected["revision"])
                    git(clone, "revert", "--no-edit", "HEAD")
                    self.assertEqual(read("--area", "support")["documents"], selected["documents"])
                if name == "east":
                    clone = home / "knowledge"
                    (clone / POLICY).write_text("Support suspended", encoding="utf-8")
                    git(clone, "commit", "-am", "Withdraw support access locally")
                    read("--session", "same-name", "--area", "support", reject=True)
                    read("--start", "new")
                    self.assertEqual(read("--session", "new", "--area", "support")["documents"][0]["text"],
                                     "Support suspended")
                    git(clone, "rm", POLICY)
                    git(clone, "commit", "-m", "Remove local policy")
                    read("--area", "support", reject=True)
                del cfg["areas"]["support"]
                path.write_text(json.dumps(cfg), encoding="utf-8")
                read("--area", "support", reject=True)
                read("--session", "same-name", "--area", "support", reject=True)
