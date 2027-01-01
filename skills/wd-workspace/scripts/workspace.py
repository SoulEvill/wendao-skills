# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Prepare trusted workspace maps and verify routing before handing off a review."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import workspace_v1 as v1


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def git(repo, *args):
    env = {k: val for k, val in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0",
               GIT_GRAFT_FILE=os.devnull)
    return subprocess.check_output(
        ["git", "-c", "core.commitGraph=false", "-c", "core.hooksPath=" + os.devnull,
         "-c", "core.fsmonitor=false", "--no-replace-objects", "--literal-pathspecs",
         "-C", str(repo), *args],
        env=env, timeout=15, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )


def primary(repo):
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    root = Path(os.fsdecode(common.rstrip(b"\n"))).resolve(strict=True)
    require(root.name == ".git", "Expected a normal Git checkout")
    return root.parent


def portable(cfg, project):
    require(cfg.get("version") == 1 and "checkout" in cfg, "Explicit version 1 and checkout required")
    require(cfg["project"] == project, "Wrong project")
    v1._path(cfg["checkout"])
    require("project" in cfg["areas"], "Missing default project area")
    if "git" in cfg["source"]:
        v1._path(cfg["source"]["git"])
    # Empty path lists denote explicit-only selections in the installed reader.
    for area in cfg["areas"].values():
        require(len(set(area["docs"])) <= v1.MAX_DOCUMENTS, "Single area over document limit")


def binding(opts):
    path, cfg, digest = v1._binding(opts.repo, opts.workspace, opts.expect_map)
    portable(cfg, opts.project)
    product = primary(opts.repo)
    target = path.parent / cfg["checkout"]
    require(target.resolve() == target and target == product, "Use a real checkout path")
    if "git" in cfg["source"]:
        notes = path.parent / cfg["source"]["git"]
        require(notes.resolve(strict=True) == notes and primary(notes) == notes,
                "Expected a separate local knowledge checkout")
        for root in (product, opts.repo.resolve(), current_root(opts.repo)):
            require(notes != root and notes not in root.parents and root not in notes.parents,
                    "Keep knowledge separate from the product")
    return path, cfg, digest


def current_root(repo):
    return Path(os.fsdecode(git(repo, "rev-parse", "--show-toplevel").rstrip(b"\n"))).resolve()


def create(opts):
    dest = opts.workspace.absolute()
    require(dest.parent.resolve(strict=True) == dest.parent, "Choose a trusted real directory")
    require(not dest.is_symlink() and not dest.exists(), "Destination already exists")
    require(opts.repo.resolve() == primary(opts.repo), "Initialize from the primary checkout")
    require(dest.parent != opts.repo.resolve() and opts.repo.resolve() not in dest.parents,
            "Keep the map outside the checkout")
    raw = sys.stdin.buffer.read(262145)
    require(0 < len(raw) <= 262144, "Expected a map of at most 256 KiB on stdin")
    portable(v1._parse(raw), opts.project)
    with tempfile.NamedTemporaryFile(dir=dest.parent) as candidate:
        candidate.write(raw)
        candidate.flush()
        opts.workspace = Path(candidate.name)
        _, cfg, digest = binding(opts)
        result = verify_cases(cfg, digest, opts.cases)
        os.link(candidate.name, dest)
    return summary(cfg, digest, result)


def verify_cases(cfg, digest, path):
    if path is None:
        return 0
    cases = json.loads(path.read_bytes(), object_pairs_hook=v1._unique)
    require(isinstance(cases, list) and cases, "Expected nonempty routing cases")
    for n, case in enumerate(cases, 1):
        require(isinstance(case, dict) and set(case) == {"changed", "documents", "unmatched"}
                and all(isinstance(a, list) and all(isinstance(x, str) for x in a)
                        for a in case.values()) and case["changed"], "Invalid route case")
        found = v1._select(cfg, digest, case["changed"], set(), None)
        actual = [d["path"] for d in found["documents"]]
        require(actual == case["documents"] and found["unmatched"] == case["unmatched"],
                f"Routing mismatch in case {n}")
    return len(cases)


def summary(cfg, digest, count):
    return dict(project=cfg["project"], version=1, workspace_sha256=digest,
                binding="verified", route_cases=count, knowledge="unverified")


def exact_commit(repo, oid):
    resolved = git(repo, "rev-parse", "--verify", "--end-of-options", oid + "^{commit}")
    require(resolved.strip() == oid.encode(), "Expected an exact commit in this repository")


def reader_packet(expected):
    raw = sys.stdin.buffer.read(1048577)
    require(len(raw) <= 1048576, "Review envelope too large")
    packet = json.loads(raw, object_pairs_hook=v1._unique)
    require(isinstance(packet, dict) and type(packet.get("version")) is int
            and isinstance(packet.get("documents"), list), "Invalid evidence")
    metadata = dict(packet, documents=[])
    total = 0
    for doc in packet["documents"]:
        require(isinstance(doc, dict) and isinstance(doc.get("text"), str)
                and "\0" not in doc["text"], "Expected a complete text document")
        total += len(doc["text"].encode())
        metadata["documents"].append({k: val for k, val in doc.items() if k != "text"})
    require(total <= v1.MAX_BYTES and metadata == expected, "Review evidence does not match scope")
    return packet


def review(opts, cfg, digest):
    """Build or verify shared evidence for exactly this trusted comparison."""
    base, head, revision = (v1._id(x) for x in (opts.base, opts.head, opts.revision))
    require(git(opts.repo, "rev-parse", "--is-shallow-repository").strip() == b"false",
            "Cannot verify a complete comparison in a shallow product repository")
    for commit in (base, head):
        exact_commit(opts.repo, commit)
    ancestors = git(opts.repo, "merge-base", "--all", base, head).decode().splitlines()
    require(len(ancestors) == 1, "Need one unambiguous merge base")
    raw = git(current_root(opts.repo), "diff", "--no-relative", "--no-ext-diff", "--no-textconv", "--no-renames",
              "--ignore-submodules=none", "--name-only", "-z", ancestors[0], head, "--")
    require(raw and raw.endswith(b"\0"), "Empty or incomplete change")
    paths = raw[:-1].decode().split("\0")
    expected = v1._select(cfg, digest, paths, set(), None)
    expected["changed"] = sorted(set(paths))
    if expected["unmatched"]:
        missing = expected["unmatched"]
        raise ValueError(f"Unmatched change paths ({len(missing)}). First paths "
                         + json.dumps(missing[:5])[:1000])
    if opts.paths_only:
        return dict(project=cfg["project"], base=base, head=head, merge_base=ancestors[0],
                    changed=paths, documents=[d["path"] for d in expected["documents"]],
                    workspace_sha256=digest)
    expected["revision"] = revision
    expected["source"] = cfg["source"].get("github", "local-git")
    if opts.session:
        expected["session"] = opts.session
    packet = expected if opts.from_git else reader_packet(expected)
    # Only the trusted selection supplies paths, even when checking reader JSON.
    require("git" in cfg["source"], "Offline review proof requires local Git knowledge")
    notes = opts.workspace.resolve().parent / cfg["source"]["git"]
    exact_commit(notes, revision)
    remaining = v1.MAX_BYTES
    for spec, doc in zip(expected["documents"], packet["documents"]):
        path = spec["path"]
        info, _, name = git(notes, "ls-tree", "-zl", revision, "--", path).partition(b"\t")
        require(name == path.encode() + b"\0", "Missing document")
        mode, kind, oid, size = info.split()
        supplied = None if opts.from_git else doc["text"].encode()
        require(mode in (b"100644", b"100755") and kind == b"blob"
                and (supplied is None or len(supplied) == int(size)),
                "Knowledge text mismatch")
        require(int(size) <= remaining,
                f"Shared document budget exceeded ({v1.MAX_BYTES // 1024} KiB total). "
                "Narrow the review scope.")
        body = git(notes, "cat-file", "blob", oid.decode())
        require(len(body) == int(size) and b"\0" not in body, "Knowledge text mismatch")
        remaining -= len(body)
        if supplied is None:
            doc["text"] = body.decode()
        else:
            require(supplied == body, "Knowledge text mismatch")
    require(v1.inspect_map(opts.workspace)[1] == digest, "Map changed during verification")
    result = dict(project=cfg["project"], base=base, merge_base=ancestors[0], head=head,
                  knowledge=revision, workspace_sha256=digest, verified=True,
                  changed=expected["changed"], documents=[d["path"] for d in expected["documents"]])
    if opts.emit:
        result["evidence"] = packet
    return result


def main():
    arg = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    subs = arg.add_subparsers(dest="action", required=True)
    for mode, help_text in (("init", "Validate stdin before exclusively creating a trusted map"),
                            ("check", "Validate the host binding and optional routing cases"),
                            ("review", "Verify reader JSON or build evidence from local Git")):
        p = subs.add_parser(mode, help=help_text, allow_abbrev=False)
        p.add_argument("--repo", type=Path, default=Path.cwd())
        p.add_argument("--project", required=True)
        p.add_argument("--workspace", type=Path, required=mode == "init")
        p.add_argument("--expect-map", help="Trusted map SHA-256")
        if mode != "review":
            p.add_argument("--cases", type=Path)
        else:
            for flag in ("--base", "--head", "--revision"):
                p.add_argument(flag, required=True)
            source = p.add_mutually_exclusive_group()
            source.add_argument("--session")
            source.add_argument("--from-git", action="store_true",
                                help="Read shared documents from the frozen local revision without stdin")
            group = p.add_mutually_exclusive_group()
            group.add_argument("--paths-only", action="store_true")
            group.add_argument("--emit", action="store_true")
    opts = arg.parse_args()
    if opts.action == "review" and opts.from_git and opts.paths_only:
        arg.error("--from-git cannot be combined with --paths-only")
    try:
        if opts.action == "init":
            result = create(opts)
        else:
            opts.workspace, cfg, digest = binding(opts)
            if opts.action == "check":
                result = summary(cfg, digest, verify_cases(cfg, digest, opts.cases))
            else:
                require(opts.expect_map, "A trusted --expect-map is required for review")
                result = review(opts, cfg, digest)
        print(json.dumps(result, ensure_ascii=True))
    except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.SubprocessError) as exc:
        reason = str(exc) if type(exc) is ValueError else "Invalid input or unavailable Git data"
        arg.exit(2, "Workspace verification failed. " + reason + "\n")


if __name__ == "__main__":
    main()
