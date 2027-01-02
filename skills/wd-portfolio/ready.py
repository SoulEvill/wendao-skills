# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Assess one ticket for planning from a saved wd.py snapshot on stdin. No reservation or dispatch."""
import argparse
from collections import Counter
from datetime import datetime
from graphlib import CycleError, TopologicalSorter
import json
import re
import sys

MAX_BYTES = 8 * 1024 * 1024
ITEM_ID = re.compile(r"[A-Z][A-Z0-9-]{0,30}-[1-9][0-9]{0,10}")
WIP = ("Active", "Review")
STATES = (*WIP, "Ready", "Inbox", "Decision", "Waiting", "Parked", "Done")


class Refusal(ValueError):
    """Diagnostics include only validated identifiers, states and counts."""


def require(condition, message):
    if not condition:
        raise Refusal(message)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON key")
    return result


def invalid_number(value):
    raise Refusal("Invalid JSON number")


def records(value, field):
    require(isinstance(value, list) and all(isinstance(r, dict) for r in value),
            f"Missing or invalid {field} records")
    return value


def identifier(value):
    require(isinstance(value, str) and ITEM_ID.fullmatch(value), "Invalid ticket ID")
    return value


def label(value):
    return (isinstance(value, str) and value.isprintable() and value == value.strip()
            and 0 < len(value) <= 96)


def index_items(view):
    rows = {}
    for row in records(view.get("items"), "item"):
        key = identifier(row.get("id"))
        require(key not in rows, f"Duplicate item {key}")
        require(row.get("state") in STATES and type(row.get("held")) is bool
                and type(row.get("revision")) is int and row["revision"] > 0,
                f"Invalid state, hold or revision for {key}")
        require(label(row.get("owner")) and label(row.get("project")),
                f"Unknown owner or project for {key}")
        if row.get("parent") != "":
            identifier(row.get("parent"))
        rows[key] = row
    return rows


def acyclic(edges, kind):
    try:
        TopologicalSorter(edges).prepare()
    except CycleError as error:
        raise Refusal(f"Cyclic {kind} at {error.args[1][0]}") from None


def roadmap(view, rows):
    parents = {}
    for key, row in rows.items():
        parent = row["parent"]
        require(not parent or parent in rows, f"Missing parent {parent} for {key}")
        parents[key] = [parent] if parent else []
    acyclic(parents, "parent chain")

    tasks = {}
    for track in records(view.get("roadmap"), "roadmap"):
        for phase in records(track.get("phases"), "roadmap phase"):
            for task in records(phase.get("tasks"), "roadmap task"):
                key = identifier(task.get("id"))
                require(key in rows and key not in tasks and task.get("parent") == rows[key]["parent"],
                        f"Unknown, duplicate or inconsistent roadmap task {key}")
                after = task.get("after")
                require(isinstance(after, list), f"Invalid roadmap prerequisites for {key}")
                for dep in after:
                    identifier(dep)
                    require(dep in rows, f"Missing prerequisite {dep} for {key}")
                tasks[key] = task
    require(tasks.keys() == rows.keys(), "Incomplete roadmap coverage")
    edges = {key: task["after"] for key, task in tasks.items()}
    acyclic(edges, "roadmap prerequisite")
    # Recompute from the items. A cached display field cannot clear an edge.
    for key, deps in edges.items():
        blocked = [d for d in deps if rows[d]["held"] or rows[d]["state"] != "Done"]
        require(tasks[key].get("blockers") == blocked, f"Conflicting roadmap blockers for {key}")
    return edges


def check_coverage(view, rows, target):
    failures = view.get("failures")
    require(isinstance(failures, list), "Unknown snapshot coverage")
    warnings = {key + " · target location unrecorded" for key in rows}
    for gap in failures:
        require(isinstance(gap, str) and gap in warnings,
                "Incomplete roadmap, project or assignment coverage. Inspect snapshot failures")
    projects = {}
    for project in records(view.get("projects"), "project coverage"):
        name = project.get("name")
        require(label(name) and name not in projects and project.get("unavailable", False) is False
                and type(project.get("total")) is int and project["total"] >= 0,
                "Unknown project coverage")
        projects[name] = project["total"]
    require(target["project"] in projects, "Unknown target project coverage")
    # threadIndex contains the per-project lists, excluding separately fetched delegates.
    listed = Counter()
    seen = set()
    for thread in records(view.get("threadIndex"), "thread coverage"):
        name, key = thread.get("project"), thread.get("id")
        require(label(name) and isinstance(key, str) and key.strip() and key not in seen,
                "Ambiguous thread coverage")
        seen.add(key)
        listed[name] += 1
    require(listed == Counter(projects), "Incomplete project thread coverage")
    for thread in records(target.get("threads"), "linked thread coverage"):
        require(type(thread.get("waitingForInput")) is bool, "Unknown owner input coverage")
        require(not thread["waitingForInput"], "Linked thread needs owner input")
    return len(failures)


def assess(view, key, limit, blocked_owners):
    require(isinstance(view, dict), "Expected a saved wd.py snapshot")
    stamp = view.get("generatedAt")
    require(isinstance(stamp, str) and re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z", stamp), "Invalid snapshot timestamp")
    datetime.fromisoformat(stamp)
    rows = index_items(view)
    require(key in rows, f"Missing ticket {key}")
    target = rows[key]
    edges = roadmap(view, rows)
    warnings = check_coverage(view, rows, target)
    require(not target["held"], f"{key} is held")
    state = target["state"]
    require(state in ("Ready", *WIP), f"{key} is {state}. Check the item with its owner")
    require(target["owner"] not in blocked_owners, f"{key} owner is blocked")

    parent = target["parent"]
    while parent:
        require(not rows[parent]["held"], f"Parent {parent} is held")
        require(rows[parent]["state"] != "Done", f"Parent {parent} is closed")
        parent = rows[parent]["parent"]

    pending, seen = edges[key].copy(), set()
    while pending:
        dep = pending.pop()
        if dep in seen:
            continue
        seen.add(dep)
        row = rows[dep]
        require(not row["held"], f"Prerequisite {dep} is held")
        require(row["state"] == "Done", f"Prerequisite {dep} is {row['state']}")
        pending.extend(edges[dep])

    occupied = sum(row["state"] in WIP for row in rows.values())
    projected = occupied + (state not in WIP)
    require(projected <= limit, f"Projected WIP {projected}/{limit} exceeds the limit")
    warning = f" · target location unrecorded for {warnings} item(s)" if warnings else ""
    return (f"{stamp} · {key} r{target['revision']} · {state} · projected WIP {projected}/{limit}"
            f"{warning}\nPlanning checks passed. No reservation or dispatch.")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, allow_abbrev=False,
        epilog="Example: uv run --offline ready.py --id D-1 --limit 2 --coverage complete < snapshot.json")
    parser.add_argument("--id", required=True, action="append", help="one ticket ID")
    parser.add_argument("--limit", required=True, action="append", type=int,
                        help="current global WIP limit (1 to 100)")
    parser.add_argument("--coverage", choices=("complete", "unknown"), action="append", default=[],
                        help="independently verified roadmap, assignment and owner coverage")
    parser.add_argument("--blocked-owner", action="append", default=[], help="exact owner name, repeatable")
    args = parser.parse_args()
    try:
        require(len(args.id) == len(args.limit) == 1 and len(args.coverage) <= 1,
                "Supply --id, --limit and --coverage once each")
        require(args.coverage == ["complete"], "Unknown coverage. Verify inputs first")
        require(1 <= args.limit[0] <= 100, "Expected a WIP limit from 1 to 100")
        require(all(map(label, args.blocked_owner)), "Invalid blocked owner")
        require(not sys.stdin.isatty(), "Supply a saved wd.py snapshot on stdin")
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        require(len(raw) <= MAX_BYTES, "Snapshot exceeds 8 MiB")
        view = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid_number)
        result = assess(view, identifier(args.id[0]), args.limit[0], args.blocked_owner)
    except Refusal as error:
        parser.error(str(error))
    except (ValueError, RecursionError, OSError):
        parser.error("Supply one readable UTF-8 JSON snapshot with a valid timestamp")
    sys.stdout.reconfigure(encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main()
