# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Diagnose overlapping writers and stalled attempts from one offline JSON inventory on stdin."""
import argparse
from itertools import combinations
import json
import re
import sys
import time
import unicodedata

MAX_BYTES = 256 * 1024
REPO_PART = r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,95}"
RECOVERY = [
    "Hold new starts and retries. Never reclaim automatically, even after a timeout.",
    "Check each affected attempt, pending input, access and unsaved changes with its owner once.",
    "If unresolved, escalate and stop. Otherwise verify retirement, refresh coverage and "
    "require separate host authorization and reservation before writing.",
]


def distinct(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return data


def scope_key(path):
    if (not isinstance(path, str) or not path.isprintable() or len(path) > 512
            or any(c in path for c in "\\:*?[]")
            or any(part.strip() != part or part.casefold() in ("", ".", "..", ".git")
                   for part in path.split("/"))):
        raise ValueError("Expected literal repository-relative paths without traversal")
    # Reorder combining marks before folding can turn one into a base letter.
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", path).casefold())


def intersection(left, right):
    for a in left:
        for b in right:
            if a == b or a.startswith(b + "/"):
                return b
            if b.startswith(a + "/"):
                return a
    return None


def diagnose(data, stall_seconds, now):
    if not isinstance(data, dict) or data.keys() - {"observed_at", "complete", "attempts"}:
        raise ValueError("Expected a writer inventory")
    observed = data.get("observed_at")
    if type(observed) is not int or observed <= 0:
        raise ValueError("Expected observed_at in Unix seconds")
    gaps, alerts, overlaps = [], [], []
    if not 0 <= now - observed <= 300:
        gaps.append("Stale or future inventory")
    if data.get("complete") is not True:
        gaps.append("Writer coverage unconfirmed")
    attempts = data.get("attempts")
    if not isinstance(attempts, list) or len(attempts) > 32:
        raise ValueError("Expected an explicit list of up to 32 attempts")

    writers = {}
    for row in attempts:
        if not isinstance(row, dict) or row.keys() - {
            "id", "repo", "worktree", "state", "scope", "last_progress_at"
        }:
            raise ValueError("Unexpected attempt fields")
        for key in ("id", "worktree"):
            value = row.get(key)
            if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_:.%-]{1,128}", value):
                raise ValueError(f"Invalid attempt {key}")
        attempt, repo, state = row["id"], row.get("repo"), row.get("state")
        if attempt in writers:
            raise ValueError("Duplicate attempt ID")
        if not isinstance(repo, str) or not re.fullmatch(f"{REPO_PART}/{REPO_PART}", repo):
            raise ValueError("Expected repository key OWNER/NAME")
        if state not in ("queued", "running", "waiting", "paused", "timed_out", "manual"):
            raise ValueError("Missing or unsupported attempt state")
        scope = row.get("scope")
        if scope is None or scope == []:
            gaps.append(f"{attempt} has no known scope")
            scope = []
        if not isinstance(scope, list) or len(scope) > 32:
            raise ValueError("Expected up to 32 paths per attempt")
        # Isolation by worktree does not isolate edits to the same repository path.
        writers[attempt] = repo.casefold(), [scope_key(path) for path in scope]

        progress = row.get("last_progress_at")
        if progress is None:
            gaps.append(f"{attempt} lacks progress evidence")
        elif type(progress) is not int or not 0 < progress <= observed:
            raise ValueError("Expected last_progress_at no later than observed_at")
        if state in ("paused", "timed_out"):
            alerts.append(dict(attempt=attempt, reason=state))
        elif progress is not None and observed - progress >= stall_seconds:
            alerts.append(dict(attempt=attempt, reason="stalled", idle_seconds=observed - progress))

    for (first, (repo, left)), (second, (other, right)) in combinations(writers.items(), 2):
        if repo == other:
            path = intersection(left, right)
            if path is not None:
                overlaps.append(dict(attempts=[first, second], path=path))
    attention = gaps or alerts or overlaps
    return dict(observed_at=observed, status="attention" if attention else "no_findings",
                gaps=gaps, alerts=alerts, overlaps=overlaps, recovery=RECOVERY if attention else [])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
        epilog="See writers.md for examples. Exit 0 for no findings, 1 for attention, "
               "2 for invalid input. Never reserves or reclaims work.")
    parser.add_argument("--stall-seconds", required=True, type=int, action="append",
                        help="flag attempts without progress for at least this many seconds")
    args = parser.parse_args()
    if len(args.stall_seconds) != 1:
        parser.error("Supply --stall-seconds only once")
    threshold = args.stall_seconds[0]
    if threshold <= 0:
        parser.error("Expected a positive stall threshold")
    raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        parser.error("Inventory exceeds 256 KiB")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=distinct)
    except (ValueError, RecursionError):
        parser.error("Expected UTF-8 JSON with distinct keys")
    try:
        report = diagnose(data, threshold, int(time.time()))
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(report, sort_keys=True))
    return 1 if report["status"] == "attention" else 0


if __name__ == "__main__":
    sys.exit(main())
