"""Print a single synthetic evidence packet. No key, agent or upstream files needed."""
import argparse
from functools import cache
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

DATA = Path(__file__).resolve().parent


def environment(home):
    return dict(PATH=os.environ["PATH"], HOME=str(home), GIT_CONFIG_NOSYSTEM="1",
                GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
                GIT_TERMINAL_PROMPT="0", GIT_AUTHOR_DATE="2001-01-01T00:00:00Z",
                GIT_COMMITTER_DATE="2001-01-01T00:00:00Z", GIT_OPTIONAL_LOCKS="0")


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", *args],
        cwd=repo, env=environment(repo.parent), text=True, stderr=subprocess.PIPE, timeout=10).strip()


def commit(repo, message):
    git(repo, "add", ".")
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


def history(repo):
    git(repo, "init", "-qb", "main", "--template=")
    revisions = {}
    source = repo / "views.py"
    for label, screen, export in (("start", "rows", "rows"),
                                  ("one", "sorted(rows)", "rows"),
                                  ("both", "sorted(rows)", "sorted(rows)"),
                                  ("loss", "sorted(rows)", "sorted(set(rows))")):
        if label == "loss":
            git(repo, "checkout", "-qb", "topic", revisions["one"])
        source.write_bytes((
            "import json, sys\n"
            "for rows in json.load(sys.stdin):\n"
            f"    print(json.dumps(dict(screen={screen}, export={export})))\n").encode())
        revisions[label] = commit(repo, label)
    git(repo, "checkout", "-qb", "delivery", revisions["start"])
    git(repo, "merge", "--squash", "main")
    revisions["squash"] = commit(repo, "delivery")
    source.write_bytes(b"# unrelated uncommitted edit\n")
    return revisions


def state(repo):
    return (git(repo, "show-ref"), git(repo, "status", "--porcelain", "-b"),
            git(repo, "ls-files", "--stage"), (repo / "views.py").read_bytes())


def packets(repo, selected=None):
    cases = json.loads((DATA / "cases.json").read_bytes())
    revisions = history(repo)
    before = state(repo)
    dirty = git(repo, "diff", "--name-only").splitlines()
    if dirty != ["views.py"]:
        raise RuntimeError("Missing dirty-worktree control")

    @cache
    def artifact(rev, samples):
        # Only locally authored fixture programs from the new Git history run.
        source = git(repo, "show", rev + ":views.py")
        result = subprocess.check_output([sys.executable, "-ISB", "-c", source],
                                         input=samples, cwd=repo,
                                         env=environment(repo.parent), text=True, timeout=10)
        return dict(parents=git(repo, "show", "-s", "--format=%P", rev).split(),
                    blob=git(repo, "rev-parse", rev + ":views.py"),
                    outputs=[json.loads(line) for line in result.splitlines()])

    results = {}
    for index, case in enumerate(cases["snapshots"], 1):
        number = f"{index:02}"
        if selected is not None and selected != number:
            continue
        base, head = revisions[case["base"]], revisions[case["head"]]
        examples = [cases["issue"]["example"]]
        trail = cases["checkpoints"].get(case["trail"])
        if trail:
            trail = dict(cases["handoff"], done=trail["done"], revision=revisions[trail["revision"]])
            examples.append(trail["example"])
        samples = json.dumps(examples)
        peer = case.get("peer")
        if peer:
            peer = dict(peer, head=revisions[peer["head"]])
        merged = revisions.get(case.get("merged_as"))
        installed = revisions.get(case.get("installed"))
        green = revisions.get(case.get("green"))
        refs = {base, head, merged, installed, green, peer and peer["head"]}
        results[number] = dict(
            issue=cases["issue"], trail=trail, peer=peer, head=head, base=base,
            merged_as=merged, installed=installed, green=green, hold=case.get("hold"),
            dirty=dirty, examples=examples, artifacts={r: artifact(r, samples) for r in refs if r})
    if before != state(repo):
        raise RuntimeError("Replay changed Git state or dirty bytes")
    return results


def encode(packet):
    return (json.dumps(packet, sort_keys=True, indent=2) + "\n").encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", help="Two-digit case number, such as 01")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as home:
        product = Path(home).resolve() / "product"
        product.mkdir()
        inputs = packets(product, args.case)
        if args.case not in inputs:
            parser.error("Unknown case. Use a two-digit case number from cases.json.")
        sys.stdout.buffer.write(encode(inputs[args.case]))
