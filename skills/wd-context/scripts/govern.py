# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Check one owner-reviewed lesson decision locally. Never apply it."""
import argparse
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lesson


def read(path, expected, label):
    with lesson.directory(path.parent) as parent:
        raw = lesson.read_file(parent, path.name, lesson.LIMIT)
    lesson.require(hashlib.sha256(raw).hexdigest() == expected, f"{label} digest mismatch")
    return raw


def unique(pairs):
    result = dict(pairs)
    lesson.require(len(result) == len(pairs), "duplicate decision key")
    return result


def decision(args):
    raw = read(args.decision, args.reviewed_decision_sha256, "decision")
    try:
        record = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("expected a UTF-8 JSON decision") from None
    fields = {"version", "action", "owner", "packet_sha256", "expires"}
    if args.action == "replace":
        fields.add("predecessor_sha256")
    lesson.require(isinstance(record, dict) and set(record) == fields, "wrong decision fields")
    lesson.require(type(record["version"]) is int and record["version"] == 1,
                   "expected decision version 1")
    lesson.require(record["action"] == args.action, "wrong decision action")
    lesson.require(re.fullmatch(lesson.LABEL, args.owner) and record["owner"] == args.owner,
                   "wrong decision owner")
    try:
        expires = date.fromisoformat(record["expires"])
    except (ValueError, TypeError):
        raise ValueError("expected YYYY-MM-DD decision expiry") from None
    lesson.require(str(expires) == record["expires"], "expected YYYY-MM-DD decision expiry")
    lesson.require(datetime.now(timezone.utc).date() < expires, "expired decision")
    return record


def run(args):
    record = decision(args)
    retire = args.action == "retire"
    lesson.require((args.current == "none") == (args.action == "adopt"),
                   "use --current none only for adoption and a current packet otherwise")
    lesson.require((args.packet is None) == retire, "supply --packet only for adopt or replace")
    target = Path(args.current) if retire else args.packet
    raw = read(target, record["packet_sha256"], "packet")
    packet = lesson.validate(raw, args.audience, retire)
    result = dict(status="eligible", action=args.action, packet_sha256=record["packet_sha256"],
                  decision_sha256=args.reviewed_decision_sha256)
    if args.action == "replace":
        previous = read(Path(args.current), record["predecessor_sha256"], "predecessor")
        current = lesson.validate(previous, args.audience, True)
        lesson.require(current["id"] == packet["id"], "wrong predecessor lesson id")
        lesson.require(current != packet, "unchanged lesson")
        result["predecessor_sha256"] = record["predecessor_sha256"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     epilog="POSIX only. See govern.md for the schema and examples.")
    parser.add_argument("action", choices=("adopt", "replace", "retire"))
    parser.add_argument("--decision", action=lesson.Once, type=Path, required=True,
                        help="absolute decision JSON path")
    parser.add_argument("--reviewed-decision-sha256", action=lesson.Once, required=True,
                        help="independently approved SHA-256 of that decision")
    parser.add_argument("--owner", action=lesson.Once, required=True, help="expected owner label")
    parser.add_argument("--audience", action=lesson.Once, required=True, help="expected lesson audience")
    parser.add_argument("--current", action=lesson.Once, required=True,
                        help="absolute current packet path or none for adopt")
    parser.add_argument("--packet", action=lesson.Once, type=Path,
                        help="absolute proposed packet path for adopt or replace")
    args = parser.parse_args()
    if os.name != "posix":
        parser.error("requires POSIX file operations")
    try:
        print(json.dumps(run(args), sort_keys=True))
    except OSError as exc:
        parser.error(f"cannot read local evidence: {exc.strerror}")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
