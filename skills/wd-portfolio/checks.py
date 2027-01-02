# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Compare one GitHub Actions snapshot on stdin with an expected PR head. Offline only."""
import argparse
import json
import re
import sys


LIMIT = 2 * 1024 * 1024
PENDING = {"queued", "in_progress", "waiting", "pending", "requested"}
RESULTS = {"success": "passed", "cancelled": "cancelled", "skipped": "skipped",
           "failure": "failed", "timed_out": "failed", "action_required": "failed",
           "startup_failure": "failed", "stale": "stale", "neutral": "neutral"}


class Gap(Exception):
    def __init__(self, status, reason):
        self.status = status
        self.reason = reason


def number(value):
    if type(value) is not int or value <= 0:
        raise ValueError("expected a positive integer")
    return value


def sha(value):
    if not re.fullmatch("[a-f0-9]{40}", value):
        raise ValueError("expected a full lowercase commit ID")
    return value


def outcome(row):
    status, result = row["status"], row["conclusion"]
    if status in PENDING and result is None:
        return "pending"
    if status == "completed" and result in RESULTS:
        return result
    raise Gap("conflict", "unrecognized or inconsistent status and conclusion")


def rows(page, key):
    items, count = page[key], page["total_count"]
    if not isinstance(items, list) or type(count) is not int or count < 0:
        raise ValueError("invalid list response")
    if len(items) > 100 or count > 100:
        raise Gap("missing", "snapshot exceeds one page")
    unique = {}
    for row in items:
        identity = number(row["id"]), number(row["run_attempt"])
        sha(row["head_sha"])
        outcome(row)
        if identity in unique:
            # Dict equality conflates integers with floats and booleans, even in nested fields.
            previous = json.dumps(unique[identity], sort_keys=True)
            if previous != json.dumps(row, sort_keys=True):
                raise Gap("conflict", "inconsistent duplicate in " + key)
        else:
            unique[identity] = row
    if len(unique) != count:
        raise Gap("missing", "incomplete count in " + key)
    return unique.values()


def latest(page, target):
    matches, identities, numbers = [], {}, {}
    stale = False
    for run in rows(page, "workflow_runs"):
        repo, path, event = run["repository"]["full_name"], run["path"], run["event"]
        # An incomplete run cannot safely be classified as unrelated.
        if not all(isinstance(value, str) and value.strip() for value in (repo, path, event)):
            raise ValueError("invalid workflow metadata")
        seq = number(run["run_number"])
        prs = run["pull_requests"]
        if not isinstance(prs, list):
            raise ValueError("invalid PR associations")
        links = {number(pr["number"]) for pr in prs}
        scope = repo.lower(), path, event
        identity = scope, run["head_sha"], seq, links
        if identities.setdefault(run["id"], identity) != identity:
            raise Gap("conflict", "run identity changed between attempts")
        if scope != (target.repo, target.workflow, target.event):
            continue
        if run["head_sha"] != target.head:
            stale = True
            continue
        if target.event == "pull_request" and target.pr not in links:
            if not links:
                raise Gap("missing", "run has no PR association")
            continue
        if numbers.setdefault(seq, run["id"]) != run["id"]:
            raise Gap("conflict", "ambiguous workflow run number")
        matches.append(run)
    if not matches:
        raise Gap("stale" if stale else "missing", "no matching workflow run")
    return max(matches, key=lambda r: (r["run_number"], r["run_attempt"]))


def reconcile(data, target, report):
    pr = data["pr"]
    if (pr["base"]["repo"]["full_name"].lower() != target.repo
            or number(pr["number"]) != target.pr):
        raise Gap("conflict", "wrong repository or PR")
    if sha(pr["head"]["sha"]) != target.head:
        raise Gap("stale", "PR head differs from the requested commit")
    run = latest(data["runs"], target)
    rid, attempt = run["id"], run["run_attempt"]
    report.update(run=rid, attempt=attempt, conclusion=run["conclusion"],
                  url=f"https://github.com/{target.repo}/actions/runs/{rid}/attempts/{attempt}")
    jobs = {}
    older = False
    for job in rows(data["jobs"], "jobs"):
        if number(job["run_id"]) != rid or job["head_sha"] != target.head:
            raise Gap("conflict", "job belongs to another run or commit")
        if job["run_attempt"] > attempt:
            raise Gap("stale", "job is newer than the run observation")
        if job["run_attempt"] < attempt:
            older = True
            continue
        name = job["name"]
        if not isinstance(name, str) or not name.strip() or len(name) > 256:
            raise ValueError("invalid job name")
        if name in jobs:
            raise Gap("conflict", "multiple jobs with the same name")
        jobs[name] = outcome(job)
    missing = sorted(set(target.require) - jobs.keys())
    report.update(jobs=jobs, missing=missing)
    result = outcome(run)
    if result == "pending":
        return "pending"
    if "pending" in jobs.values():
        raise Gap("conflict", "unfinished job in a completed run")
    if result != "success":
        return RESULTS[result]
    if missing:
        raise Gap("stale" if older else "missing", "required jobs absent from this attempt")
    required = {jobs[name] for name in target.require}
    if required == {"success"}:
        return "passed"
    if required <= {"success", "skipped"}:
        return "skipped"
    raise Gap("conflict", "successful run with nonpassing required jobs")


def distinct(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON keys")
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
        epilog="See checks.md for gh GET examples. Exit 0 only for a complete pass, "
               "1 for other observations, 2 for invalid input.")
    parser.add_argument("--repo", required=True, type=str.lower, metavar="OWNER/REPO")
    parser.add_argument("--pr", required=True, type=int, help="expected PR number")
    parser.add_argument("--head", required=True, help="expected full lowercase commit SHA")
    parser.add_argument("--workflow", required=True, help="exact .github/workflows/... path")
    parser.add_argument("--event", required=True, choices=("pull_request", "push", "workflow_dispatch"))
    parser.add_argument("--require", required=True, action="append", metavar="JOB",
                        help="exact job display name, repeat for every required matrix entry")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9-]+/[a-z0-9_.-]+", args.repo) or args.repo.split("/")[1] in (".", ".."):
        parser.error("expected OWNER/REPO")
    if not re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", args.workflow):
        parser.error("expected a workflow file path")
    if args.pr < 1 or not re.fullmatch("[a-f0-9]{40}", args.head) or not all(n.strip() for n in args.require):
        parser.error("expected positive PR, full lowercase commit ID and nonempty job names")
    report = dict(repo=args.repo, pr=args.pr, head=args.head, workflow=args.workflow,
                  event=args.event, required=sorted(set(args.require)))
    raw = sys.stdin.buffer.read(LIMIT + 1)
    if len(raw) > LIMIT:
        parser.error("snapshot exceeds 2 MiB")
    try:
        data = json.loads(raw, object_pairs_hook=distinct)
        report["status"] = reconcile(data, args, report)
    except Gap as gap:
        report.update(status=gap.status, reason=gap.reason)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        parser.error("invalid JSON or missing/invalid observation fields (see checks.md)")
    print(json.dumps(report, sort_keys=True))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
