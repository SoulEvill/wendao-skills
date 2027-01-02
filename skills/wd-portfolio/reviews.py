# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""List independent review evidence for one candidate from JSON on stdin. Offline only."""
import argparse
import json
import re
import sys


LIMIT = 256 * 1024
STATES = ("pending", "failed", "cancelled", "changes_requested", "reviewed")


class Invalid(ValueError):
    """Fixed diagnostics for private input."""


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"supply {option_string} only once")
        setattr(namespace, self.dest, values)


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise Invalid("duplicate JSON key")
    return obj


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,95}", value):
        raise Invalid("expected a stable identity of up to 96 ASCII characters")
    return value.lower()


def comparison(base, head):
    for pin in (base, head):
        if (not isinstance(pin, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", pin)
                or not pin.strip("0")):
            raise Invalid("expected full nonzero lowercase commit IDs")
    if base == head or len(base) != len(head):
        raise Invalid("expected different base and head commits of the same length")
    return base, head


def roster(values):
    names = [identity(value) for value in values]
    if len(names) > 64 or len(set(names)) != len(names):
        raise Invalid("expected at most 64 distinct identities per role")
    return names


def queue(snapshot, repo, pins, reviewers):
    if not isinstance(snapshot, dict) or snapshot.keys() != {"reviews", "total_count"}:
        raise Invalid("expected reviews and total_count")
    rows, count = snapshot["reviews"], snapshot["total_count"]
    if not isinstance(rows, list) or type(count) is not int or len(rows) != count or count > 512:
        raise Invalid("expected a complete list of up to 512 attempts")
    attempts = {name: {} for name in reviewers}
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {"repo", "base", "head", "reviewer", "attempt", "status"}:
            raise Invalid("missing or unexpected review fields")
        reviewer = identity(row["reviewer"])
        if row["repo"] != repo or reviewer not in attempts:
            raise Invalid("unexpected repository or reviewer")
        attempt, status = row["attempt"], row["status"]
        if type(attempt) is not int or not 1 <= attempt < 2**53 or status not in STATES:
            raise Invalid("invalid attempt number or review status")
        if attempt in attempts[reviewer]:
            raise Invalid("duplicate attempt for a reviewer")
        attempts[reviewer][attempt] = comparison(row["base"], row["head"]), status

    result = []
    for reviewer, history in attempts.items():
        if not history:
            result.append(dict(reviewer=reviewer, status="missing"))
            continue
        # Distinct positive numbers cover 1..N exactly when the maximum is N.
        latest = max(history)
        if latest != len(history):
            raise Invalid("expected consecutive attempts starting at 1 for each reviewer")
        observed, status = history[latest]
        entry = dict(reviewer=reviewer, attempt=latest, status=status)
        if observed != pins:
            entry.update(status="stale", observed_base=observed[0], observed_head=observed[1],
                         observed_status=status)
        result.append(entry)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
        epilog="See reviews.md for examples. Exit 0 for recorded reviews, 1 for gaps, "
               "2 for invalid input. No approval or dispatch.")
    parser.add_argument("--repo", required=True, action=Once, help="exact repository identifier")
    parser.add_argument("--base", required=True, action=Once, help="full candidate base commit")
    parser.add_argument("--head", required=True, action=Once, help="full candidate head commit")
    parser.add_argument("--author", required=True, action="append", help="repeat for every writer")
    parser.add_argument("--reviewer", required=True, action="append", help="repeat for each required reviewer")
    args = parser.parse_args()
    try:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,191}", args.repo):
            raise Invalid("expected a repository identifier of up to 192 ASCII characters")
        pins = comparison(args.base, args.head)
        authors, reviewers = roster(args.author), roster(args.reviewer)
        if set(authors).intersection(reviewers):
            raise Invalid("authors cannot review their own work")
        raw = sys.stdin.buffer.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise Invalid("snapshot exceeds 256 KiB")
        snapshot = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        entries = queue(snapshot, args.repo, pins, reviewers)
    except Invalid as error:
        parser.error(str(error))
    except (ValueError, RecursionError, OSError):
        parser.error("expected one readable UTF-8 JSON snapshot")
    print(json.dumps(dict(repo=args.repo, base=args.base, head=args.head, queue=entries)))
    return 0 if all(entry["status"] == "reviewed" for entry in entries) else 1


if __name__ == "__main__":
    sys.exit(main())
