# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Audit target locations in a saved wd.py snapshot on stdin. Offline and read-only."""
import argparse
from datetime import datetime
import json
import re
import sys

LIMIT = 8 * 1024 * 1024
FIELDS = ("scope", "repo", "component", "skill", "path")
STATES = ("Inbox", "Ready", "Active", "Review", "Decision", "Waiting", "Parked", "Done")


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


def invalid_number(value):
    raise ValueError("Invalid JSON number")


def parse(text):
    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid_number)


def stamp(value):
    if isinstance(value, str) and re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z", value):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    raise ValueError("Expected a UTC snapshot or evidence timestamp")


def records(rows, field):
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Expected snapshot {field} records")
    return rows


def revision(row):
    number = row.get("revision")
    if type(number) is not int or not 1 <= number < 2**53:
        raise ValueError("Invalid item or evidence revision")
    return number


def target_key(target):
    if not isinstance(target, dict) or target.keys() != set(FIELDS):
        raise ValueError("Expected scope, repo, component, skill and path on each target")
    for name, label in target.items():
        if name == "skill" and label == "":
            continue
        if (not isinstance(label, str) or not label.isprintable() or label != label.strip()
                or not 1 <= len(label) <= 300):
            raise ValueError(f"Invalid target {name}")
    return tuple(target[name] for name in FIELDS)


def reports(row, end):
    seen = set()
    for fact in records(row.get("evidence"), "evidence"):
        event, summary = fact.get("id"), fact.get("summary")
        if (not isinstance(event, str) or not re.fullmatch(r"[A-Za-z0-9_:.%-]{1,220}", event)
                or event in seen or fact.get("item") != row["id"]
                or revision(fact) > row["revision"] or stamp(fact.get("at")) > end):
            raise ValueError("Duplicate event or invalid evidence binding or time")
        seen.add(event)
        if (not isinstance(summary, str) or not summary.strip() or len(summary) > 800
                or re.search(r"[\x00-\x1f\x7f]", summary)):
            raise ValueError("Invalid evidence summary")
        report = dict(event=event, revision=fact["revision"], at=fact["at"], kind="unclassified")
        summary = summary.strip()
        if summary.startswith("WD-LOC1"):
            try:
                prefix, kind, payload = summary.split(" ", 2)
                if prefix != "WD-LOC1" or kind not in ("proposed", "delivered"):
                    raise ValueError
                target = parse(payload)
                target_key(target)
                report.update(kind=kind, target=target)
            except (ValueError, RecursionError):
                report["kind"] = "invalid"
        yield report


def audit(row, end, warnings):
    key = row["id"]
    number = revision(row)
    if row.get("state") not in STATES:
        raise ValueError(f"Invalid state for {key}")
    locations = records(row.get("locations", []), "location")
    mapped = {target_key(t) for t in locations}
    evidence = list(reports(row, end))
    coverage = "mapped" if mapped else "evidence-only" if evidence else "absent"
    conflicts = []
    if len(mapped) != len(locations):
        conflicts.append("Duplicate mapped target")
    if mapped and (key+" · target location unrecorded" in warnings
                   or key+" · invalid target location" in warnings):
        conflicts.append("Snapshot warning contradicts mapped targets")
    proposals = {target_key(e["target"]) for e in evidence if e["kind"] == "proposed"}
    for entry in evidence:
        event = entry["event"]
        if entry["kind"] == "invalid":
            conflicts.append(f"{event} has a malformed WD-LOC1 report")
        elif "target" in entry:
            target = target_key(entry["target"])
            if mapped and target not in mapped:
                conflicts.append(f"{event} reports a target outside the map")
            if entry["kind"] == "delivered" and proposals and target not in proposals:
                conflicts.append(f"{event} reports delivery outside the recorded proposals")
    actions = []
    if conflicts:
        actions.append("Reconcile conflicting records with the owner before relying on them.")
    if not mapped:
        actions.append("Confirm the missing target with the owner and request a refreshed map for this ID.")
    return dict(id=key, state=row["state"], revision=number, coverage=coverage, proposed=locations,
                evidence=evidence, conflicts=conflicts, actions=actions)


def report(view):
    if not isinstance(view, dict) or not view.get("items"):
        raise ValueError("Supply a nonempty wd.py snapshot")
    end = stamp(view.get("generatedAt"))
    failures = view.get("failures")
    if not isinstance(failures, list) or not all(isinstance(f, str) and f.strip() for f in failures):
        raise ValueError("Expected snapshot failures list")
    warnings = set(failures)
    items, missing, seen = [], [], set()
    for row in records(view["items"], "item"):
        key = row.get("id")
        if (not isinstance(key, str) or not re.fullmatch(r"[A-Z][A-Z0-9-]{0,30}-[1-9][0-9]{0,10}", key)
                or key in seen):
            raise ValueError("Invalid or duplicate item ID")
        seen.add(key)
        item = audit(row, end, warnings)
        items.append(item)
        if not item["proposed"]:
            missing.append(key)
    attention = bool(failures or missing or any(item["conflicts"] for item in items))
    return dict(generatedAt=view["generatedAt"], attention=attention, failures=failures,
                missing=missing, items=items)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
        epilog="Example: uv run --offline coverage.py < snapshot.json. "
               "Exit 0 for mapped targets without findings, 1 for attention, 2 for invalid input. "
               "Delivery claims are unverified. See coverage.md.")
    parser.parse_args()
    if sys.stdin.isatty():
        parser.error("Supply a saved wd.py snapshot on stdin")
    try:
        raw = sys.stdin.buffer.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("Snapshot exceeds 8 MiB")
        result = report(parse(raw.decode("utf-8")))
    except (UnicodeError, json.JSONDecodeError, RecursionError, OSError):
        parser.error("Expected one readable UTF-8 JSON snapshot")
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result))
    return int(result["attention"])


if __name__ == "__main__":
    sys.exit(main())
