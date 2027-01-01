"""Exercise local workspace and review contracts. No T3 server or provider required."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile


def require(ok, what):
    if not ok:
        raise RuntimeError(what)


def trial(skills, root):
    gate = skills / "wd-workspace/scripts/workspace.py"
    reader = skills / "wd-project-context/scripts/brief.py"
    state = root / "receipts"
    state.mkdir(mode=0o700)
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
               GIT_TERMINAL_PROMPT="0", CONTEXT_SESSION_DIR=str(state),
               TMPDIR=str(root), PYTHONUTF8="1")

    def git(repo, *args):
        return sp.check_output(["git", "-C", repo, "-c", "user.name=Test", "-c",
                                "user.email=test@example.invalid", *args], env=env,
                               text=True, timeout=15).strip()

    def call(script, *args, data=None, launch=None, denied=False):
        p = sp.run([sys.executable, "-IBS", script, *args], capture_output=True, cwd=root,
                   text=True, input=data, env=env | (launch or {}), timeout=25)
        if denied:
            require(p.returncode == 2 and not p.stdout, "Expected refusal with no data")
            return p.stderr.strip()
        require(p.returncode == 0, p.stderr)
        return json.loads(p.stdout)

    def put(repo, path, text):
        target = repo / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(text, encoding="utf-8")

    def commit(repo):
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "Fixture")

    def read(repo, launch, *opts, **kw):
        return call(reader, "--repo", repo, "--json", *opts, launch=launch, **kw)

    def texts(packet):
        return [d["text"] for d in packet["documents"]]

    clock = "evaluation/simulator/clock.py"
    terms, boundary = "packs/shared/terms.md", "packs/simulator/boundaries.md"

    def check_simulator(repo, launch, review):
        base = git(repo, "rev-parse", "HEAD")
        put(repo, clock, "clock = 1\n")
        commit(repo)
        args = [*review, "--base", base, "--head", git(repo, "rev-parse", "HEAD")]
        scope = call(*args, "--paths-only", launch=launch)
        require(scope["changed"] == [clock] and scope["documents"] == [terms, boundary],
                "Expected shared terms followed by simulator boundaries")
        packet = read(repo, launch, "--session", "trial", "--changed", clock)
        require([d["path"] for d in packet["documents"]] == [terms, boundary],
                "Wrong simulator brief")
        incomplete = dict(packet, documents=packet["documents"][:1])
        reason = call(*args, "--emit", launch=launch, data=json.dumps(incomplete), denied=True)
        require("Review evidence does not match scope" in reason, "Wrong reason for missing guidance")
        result = call(*args, "--emit", launch=launch, data=json.dumps(packet))
        require(result["verified"] and result["evidence"] == packet, "Wrong simulator evidence")
        print("Simulator review verified both documents and refused shared terms alone")

    def check_review(repo, launch, project, pin):
        review = [gate, "review", "--repo", repo, "--project", project,
                  "--revision", pin["revision"], "--expect-map", launch["CONTEXT_EXPECT_MAP"],
                  "--session", "trial"]
        check_simulator(repo, launch, review)
        base = git(repo, "rev-parse", "HEAD")
        put(repo, "src/view.py", "# changed")
        commit(repo)
        head = git(repo, "rev-parse", "HEAD")
        args = [*review, "--base", base]
        paths = call(*args, "--head", head, "--paths-only", launch=launch)["changed"]
        require(paths == ["src/view.py"], "Unexpected comparison")
        selection = ["--session", "trial", *["--changed=" + p for p in paths]]
        packet = read(repo, launch, *selection)
        result = call(*args, "--head", head, launch=launch, data=json.dumps(packet))
        require(result["verified"] and result["base"] == base and result["head"] == head
                and result["knowledge"] == pin["revision"], "Evidence failed")
        writer = read(repo, launch, *selection, "--resume")
        require(len(writer["documents"]) == len(packet["documents"]) + 1, "Missing writer case")
        call(*args, "--head", head, launch=launch, data=json.dumps(writer), denied=True)
        packet["documents"][0]["text"] = "changed in transit"
        call(*args, "--head", head, launch=launch, data=json.dumps(packet), denied=True)
        put(repo, "other/file.txt", "unmapped")
        commit(repo)
        refused = call(*args, "--head", git(repo, "rev-parse", "HEAD"), "--paths-only",
                       launch=launch, denied=True)
        require("Unmatched change paths" in refused, "Wrong reason for rejecting a mixed change")
        raw = git(repo, "diff", "--no-renames", "--name-only", "-z", base, "HEAD", "--")
        mixed = raw.removesuffix("\0").split("\0")
        require(set(mixed) == {"src/view.py", "other/file.txt"}, "Missing paths")
        for paths, expected in ((mixed, "partial"), (["other/file.txt"], "missing")):
            preview = read(repo, launch, "--preview", *["--changed=" + path for path in paths])
            require(preview["unmatched"] == ["other/file.txt"], "Wrong misses")
            require(bool(preview["documents"]) == (expected == "partial"), "Wrong coverage")
        print(project, "review verified, working note and altered text refused, coverage cases OK")

    launches = {}
    for name in ("alpha", "beta"):
        app, notes, linked = (root / (name + s) for s in ("", "-notes", "-linked"))
        for repo in (app, notes):
            repo.mkdir()
            git(repo, "init", "-q", "-b", "main")
        put(app, "src/view.py", "# local test")
        commit(app)
        git(app, "worktree", "add", "-q", "--detach", linked, "HEAD")
        shared, rule, ticket = "packs/common/design.md", "packs/service/guide.md", "work/tickets/one.md"
        put(notes, shared, "Small interface")
        put(notes, rule, name + " v1")
        put(notes, terms, "A tick is one second")
        put(notes, boundary, "Stop at the final tick")
        put(notes, ticket, name + " draft")
        commit(notes)
        spec = dict(version=1, project="demo/" + name, checkout=name,
                    source={"git": notes.name, "ref": "refs/heads/main"},
                    areas={"project": {"on": ["src/"], "docs": [shared, rule]},
                           "evaluation": {"on": ["evaluation/"], "docs": [terms]},
                           "simulator": {"on": ["evaluation/simulator/"], "docs": [boundary]}},
                    tasks={"continue": ticket})
        mapping, cases = root / f"workspace.{name}.json", root / (name + ".cases")
        cases.write_text(json.dumps([dict(changed=["src/view.py", "unknown"],
                                          documents=[shared, rule], unmatched=["unknown"])]))
        args = ["--project", spec["project"], "--workspace", mapping, "--cases", cases]
        raw = json.dumps(spec)
        digest = hashlib.sha256(raw.encode()).hexdigest()
        call(gate, "init", "--repo", app, *args, "--expect-map", digest, data=raw)
        launch = dict(CONTEXT_WORKSPACE=str(mapping), CONTEXT_EXPECT_MAP=digest)
        launches[name] = launch
        require(call(gate, "check", "--repo", linked, "--project", spec["project"],
                     "--cases", cases, launch=launch)["binding"] == "verified", "Bad mount")
        pin = read(app, launch, "--start", "trial", "--task", "continue")
        review = read(linked, launch, "--session", "trial", "--changed", "src/view.py")
        require(texts(review) == ["Small interface", name + " v1"], "Bad shared data")
        require(texts(read(linked, launch, "--session", "trial", "--resume")) ==
                texts(review) + [name + " draft"], "Wrong task")
        put(notes, rule, name + " v2")
        commit(notes)
        require(texts(read(app, launch)) == ["Small interface", name + " v2"], "Latest read")
        require(texts(read(linked, launch, "--session", "trial")) == texts(review), "Pin drift")
        check_review(linked, launch, spec["project"], pin)
        print(name, "init, linked checkout, matching route, separate writer and review, pin vs latest OK")

    for a, b in (("alpha", "beta"), ("beta", "alpha")):
        own, other = launches[a], launches[b]
        reason = read(root / a, other, denied=True)
        require("different project" in reason, "Wrong refusal")
        read(root / a, own | {"CONTEXT_EXPECT_MAP": other["CONTEXT_EXPECT_MAP"]}, denied=True)
        require(texts(read(root / a, own, "--session", "trial", "--resume"))[-1] == a + " draft",
                "Same-name session collision")
    require(len(list(state.glob("*/trial.json"))) == 2, "Missing receipt")
    print("Same session name, both wrong bindings, wrong digests OK")
    # A syntactically valid project map can select any valid pack in its approved source.
    # Model the risk using test-only data. Leave the real launch and repositories untouched.
    app, notes = root / "alpha", root / "alpha-notes"
    alias = root / "mistake.json"
    cfg = json.loads((root / "workspace.alpha.json").read_text())
    cfg["areas"]["project"]["docs"] = ["packs/other/guide.md"]
    call(gate, "init", "--repo", app, "--workspace", alias,
         "--project", "demo/alpha", data=json.dumps(cfg))
    read(app, {}, "--workspace", alias, denied=True)
    put(notes, "packs/other/guide.md", "other project canary")
    commit(notes)
    require(texts(read(app, {}, "--workspace", alias)) == ["other project canary"],
            "Check whether the reader enforces a per-folder policy")
    rejected = read(app, launches["alpha"], "--workspace", alias, denied=True)
    require("fingerprint" in rejected.lower(), "Expected map rejection")
    require(texts(read(app, launches["alpha"])) == ["Small interface", "alpha v2"], "Drift")
    print("Absent pack refused. Co-located canary returned via unchecked map. Approved digest rejected changed map.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skills", type=Path, default=Path(__file__).resolve().parents[1] / "skills",
                        help="Path to the approved directory holding the two skill folders")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        trial(options.skills.resolve(strict=True), Path(tmp).resolve())
    print("PASS local contracts only. Provider access and host isolation require separate checks.")
