# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Compare a staged T3 release and separate checks.py observations offline. Read only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


SHA = r"[0-9a-f]{40}"
SKILLS = {"wd-context", "wd-workspace", "wd-meta-skill-loop", "wd-pr-review", "wd-portfolio"}
LIMIT = 2 * 1024 * 1024


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"supply {option_string} only once")
        setattr(namespace, self.dest, values)


def require(ok):
    if not ok:
        raise ValueError("invalid evidence")


def distinct(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def git(repo, *args, data=b""):
    # Only raw objects from an operator-trusted primary catalog. Never run a staged helper.
    require(repo.is_absolute() and repo.resolve(strict=True) == repo
            and stat.S_ISDIR((repo / ".git").lstat().st_mode))
    env = dict(PATH=os.defpath, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
    return subprocess.check_output(["git", "--no-replace-objects", "-c", "core.fsmonitor=false",
                                    "-c", "core.hooksPath=/dev/null", "-C", repo, *args],
                                   env=env, input=data, stderr=subprocess.DEVNULL, timeout=10)


def tree_matches(repo, commit, tree):
    query = f"{commit}\n{commit}^{{tree}}\n".encode()
    result = git(repo, "cat-file", "--batch-check=%(objectname) %(objecttype)", data=query)
    return result == f"{commit} commit\n{tree} tree\n".encode()


def manifest(repo, tree):
    raw = git(repo, "ls-tree", "-rz", tree, "--", "skills", "deploy/t3")
    require(len(raw) <= LIMIT)
    files = {}
    for entry in raw.rstrip(b"\0").split(b"\0"):
        meta, name = entry.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        path = Path(name.decode())
        require(kind == "blob" and mode in ("100644", "100755") and len(path.parts) <= 32
                and ".." not in path.parts and str(path).encode() == name)
        if path.parts[0] == "skills":
            path = path.relative_to("skills")
            require(path.parts and path.parts[0] in SKILLS)
        else:
            require(path.is_relative_to("deploy/t3"))
        require(path not in files)
        files[path] = (oid, 0o500 if mode == "100755" else 0o400)
    require(all(Path(skill, "SKILL.md") in files for skill in SKILLS)
            and files[Path("deploy/t3/host.py")][1] == 0o500)
    return files


def owned(path):
    info = path.lstat()
    require(info.st_uid == os.geteuid() and not info.st_mode & 0o022)
    return info


def stage_matches(stage, files):
    children = {}
    for path in files:
        while path != Path("."):
            children.setdefault(path.parent, set()).add(path.name)
            path = path.parent
    # Check ancestors before descending. Refuse unexpected entries without opening them.
    for directory, names in sorted(children.items(), key=lambda item: len(item[0].parts)):
        path = stage / directory
        require(owned(path).st_mode == stat.S_IFDIR | 0o500)
        with os.scandir(path) as entries:
            for entry in entries:
                if entry.name not in names:
                    return False
                names.remove(entry.name)
        if names:
            return False
    remaining = 64 * 1024 * 1024
    for name, (oid, mode) in files.items():
        path = stage / name
        info = owned(path)
        require(info.st_mode == stat.S_IFREG | mode and info.st_nlink == 1)
        remaining -= info.st_size
        require(remaining >= 0)
        with path.open("rb") as stream:
            data = stream.read(info.st_size + 1)
        if len(data) != info.st_size or hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != oid:
            return False
    return True


def compare(check, *args):
    try:
        return "match" if check(*args) else "mismatch"
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError):
        return "unverified"


def pin_matches(path, squash):
    info = owned(path)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 41)
    return path.read_bytes() in (squash.encode(), squash.encode() + b"\n")


def host(args, squash_tree):
    result = dict(pin="unverified", active="unverified", stage="unverified")
    root = args.root
    try:
        require(root.is_absolute() and root.resolve(strict=True) == root
                and stat.S_ISDIR(owned(root).st_mode))
        result["pin"] = compare(pin_matches, root / "toolkit.commit", args.squash)
        hub = root
        for part in (".local", "home", ".wendao-skills"):
            hub /= part
            require(stat.S_ISDIR(owned(hub).st_mode))
        result["active"] = compare(lambda: os.readlink(hub / "active") == args.squash)
        if squash_tree == "match":
            result["stage"] = compare(stage_matches, hub / args.squash, manifest(args.catalog, args.tree))
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError):
        pass
    return result


def job_name(value):
    return isinstance(value, str) and value.isprintable() and value.strip() and len(value) <= 256


def observation(row, expected):
    # A checks.py gap can precede run selection, notably when PR association is lost.
    status = row["status"]
    if status != "passed":
        require(status in ("missing", "skipped", "conflict", "stale", "pending",
                           "cancelled", "failed", "neutral"))
        result = dict(status=status)
        if row.get("reason") == "run has no PR association":
            result["reason"] = row["reason"]
        if status == "skipped" and isinstance(row.get("jobs"), dict):
            result["skipped"] = sorted(name for name in expected if row["jobs"].get(name) == "skipped")
        return result
    require(row.keys() == {"repo", "pr", "head", "workflow", "event", "required", "status",
                           "run", "attempt", "url", "conclusion", "jobs", "missing"})
    run, attempt = row["run"], row["attempt"]
    require(type(run) is int and run > 0 and type(attempt) is int and attempt > 0)
    require(row["url"] == f"https://github.com/{row['repo']}/actions/runs/{run}/attempts/{attempt}"
            and row["conclusion"] == "success" and row["missing"] == [])
    jobs = row["jobs"]
    require(isinstance(jobs, dict) and len(jobs) <= 100 and
            all(job_name(name) and outcome in ("success", "skipped", "failure", "cancelled",
                "timed_out", "action_required", "startup_failure", "stale", "neutral")
                for name, outcome in jobs.items()))
    require(all(jobs.get(job) == "success" for job in expected))
    return dict(status=status, run=run, attempt=attempt,
                skipped=sorted(name for name in jobs if jobs[name] == "skipped"))


def reconcile(args, expected, reports):
    results = {}
    runs = set()
    for row in reports:
        key = row["event"], row["workflow"]
        require(key in expected and key not in results and row["repo"] == args.repo and
                type(row["pr"]) is int and row["pr"] == args.pr and row["head"] == args.head
                and row["required"] == sorted(expected[key]))
        result = observation(row, expected[key])
        if "run" in result:
            require(result["run"] not in runs)
            runs.add(result["run"])
        results[key] = result
    return [dict(event=event, workflow=workflow, required=sorted(names),
                 **results.get((event, workflow), dict(status="missing")))
            for (event, workflow), names in expected.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
        epilog="Supply a JSON array of checks.py outputs on stdin. See release.md for examples. "
               "Exit 0 for a match, 1 for gaps or drift, 2 for invalid input.")
    parser.add_argument("--root", required=True, action=Once, type=Path, help="canonical absolute T3 kit root")
    parser.add_argument("--catalog", required=True, action=Once, type=Path, help="trusted absolute primary Git checkout")
    parser.add_argument("--repo", required=True, action=Once, type=str.lower, metavar="OWNER/REPO")
    parser.add_argument("--pr", required=True, action=Once, type=int, help="reviewed PR number")
    parser.add_argument("--head", required=True, action=Once, help="full reviewed PR head SHA")
    parser.add_argument("--squash", required=True, action=Once, help="full installed squash commit SHA")
    parser.add_argument("--tree", required=True, action=Once, help="approved full Git tree SHA shared by both commits")
    parser.add_argument("--expect", nargs=3, required=True, action="append",
                        metavar=("EVENT", "WORKFLOW", "JOB"), help="repeat for every independently required job")
    args = parser.parse_args()
    if os.name != "posix" or not (args.root.is_absolute() and args.catalog.is_absolute()):
        parser.error("use absolute paths on a POSIX host")
    if (not re.fullmatch(r"[a-z0-9-]+/[a-z0-9_.-]+", args.repo) or args.repo.split("/")[1] in (".", "..")
            or args.pr <= 0 or args.head == args.squash
            or not all(re.fullmatch(SHA, value) and value.strip("0")
                       for value in (args.head, args.squash, args.tree))):
        parser.error("expected OWNER/REPO, positive PR and full lowercase tree and distinct commit IDs")
    expected = {}
    for event, workflow, job in args.expect:
        if (event not in ("pull_request", "workflow_dispatch", "push") or not job_name(job)
                or not workflow.isprintable() or not re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", workflow)):
            parser.error("expected an event, exact workflow file path and nonempty job name")
        expected.setdefault((event, workflow), set()).add(job)
    if not {"pull_request", "workflow_dispatch"} <= {event for event, _ in expected}:
        parser.error("supply independent pull_request and workflow_dispatch requirements")
    try:
        raw = sys.stdin.buffer.read(LIMIT + 1)
        require(len(raw) <= LIMIT)
        reports = json.loads(raw.decode(), object_pairs_hook=distinct)
        require(isinstance(reports, list) and len(reports) <= len(expected))
        ci = reconcile(args, expected, reports)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        parser.error("expected up to 2 MiB of distinct, consistent checks.py reports for the exact targets")
    head = compare(tree_matches, args.catalog, args.head, args.tree)
    squash = compare(tree_matches, args.catalog, args.squash, args.tree)
    installation = host(args, squash)
    print(json.dumps(dict(repo=args.repo, pr=args.pr, head=args.head, squash=args.squash, tree=args.tree,
                          head_tree=head, squash_tree=squash, host=installation, ci=ci), sort_keys=True))
    return 0 if (head == squash == "match" and set(installation.values()) == {"match"}
                 and all(row["status"] == "passed" for row in ci)) else 1


if __name__ == "__main__":
    sys.exit(main())
