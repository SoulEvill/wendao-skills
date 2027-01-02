# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Report decision and capacity pressure from a saved wd.py snapshot on stdin. Offline, read-only."""
import argparse
from collections import Counter
from datetime import datetime
import json
import re
import sys

MAX_BYTES = 8 * 1024 * 1024
ITEM_ID = re.compile(r"[A-Z][A-Z0-9-]{0,30}-[1-9][0-9]{0,10}")
STATES = ("Inbox", "Ready", "Active", "Review", "Decision", "Waiting", "Parked", "Done")
BUSY = ("preparing", "queued", "starting", "running")
STATUSES = (*BUSY, "idle", "waiting", "completed", "failed", "interrupted", "cancelled", "rolled_back")


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


def invalid_number(value):
    raise ValueError("Invalid JSON number")


def records(rows, field):
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Missing or invalid {field} records")
    return rows


def label(value):
    if not isinstance(value, str) or not value.isprintable() or not value or value != value.strip():
        raise ValueError("Expected nonempty single-line identifiers and gaps")
    return value


def preview(title, values):
    ordered = sorted(values)
    sample = ", ".join(ordered[:5])
    if len(ordered) > 5:
        sample += f" (+{len(ordered) - 5} more)"
    return f"{title} {len(ordered)}" + (" · " + sample if sample else "")


def board(items, limit):
    seen, decisions, holds = set(), set(), set()
    states = Counter()
    held_wip = 0
    for row in items:
        key, state, held = label(row.get("id")), row.get("state"), row.get("held")
        if not ITEM_ID.fullmatch(key) or key in seen or state not in STATES or type(held) is not bool:
            raise ValueError("Invalid or duplicate item ID, state or hold")
        seen.add(key)
        states[state] += 1
        if state == "Decision":
            decisions.add(key)
        if held:
            holds.add(key)
            held_wip += state in ("Active", "Review")
    wip = states["Active"] + states["Review"]
    capacity = f"{wip}/{limit}" if limit is not None else f"{wip} · limit unknown"
    return [
        preview("Decision backlog", decisions - holds),
        preview("Held decisions", decisions & holds),
        preview("Holds", holds),
        f"WIP {capacity} · Active {states['Active']} · Review {states['Review']} · held {held_wip}",
    ]


def activity(view, items, gaps):
    threads = {}

    def collect(rows, field):
        for row in records(rows, field):
            key, project = label(row.get("id")), label(row.get("project"))
            status, pending = row.get("status"), row.get("pendingBackgroundTasks")
            settled, waiting = row.get("settled"), row.get("waitingForInput")
            if (status not in STATUSES or type(pending) is not int or pending < 0
                    or type(settled) is not bool or type(waiting) is not bool):
                raise ValueError("Invalid or incomplete thread activity")
            facts = project, status, pending, settled, waiting
            if threads.setdefault(key, facts) != facts:
                raise ValueError("Conflicting observations for one thread ID")

    # Only project lists contribute to project totals. Linked delegates can be absent there.
    collect(view.get("threadIndex"), "threadIndex")
    indexed = set(threads)
    listed = Counter(facts[0] for facts in threads.values())
    projects = set()
    for row in records(view.get("projects"), "project"):
        name, total = label(row.get("name")), row.get("total")
        unavailable = row.get("unavailable", False)
        if name in projects or type(unavailable) is not bool:
            raise ValueError("Duplicate project or invalid availability")
        projects.add(name)
        if unavailable or type(total) is not int or total != listed[name]:
            gaps.append(f"{name} thread list unavailable or incomplete")
    for item in items:
        collect(item.get("threads"), "linked thread")
    collect(view.get("unlinked"), "unlinked thread")
    item_projects = {label(item.get("project")) for item in items}
    if not item_projects.issubset(projects) or any(facts[0] not in projects for facts in threads.values()):
        gaps.append("Missing project coverage")
    if any(not key.startswith("workflow:") for key in threads.keys() - indexed):
        gaps.append("Thread outside the project index")
    if gaps and not threads:
        return "Thread activity unknown"
    busy = running = inputs = failed = 0
    for _, status, pending, settled, waiting in threads.values():
        if not settled:
            busy += status in BUSY or pending > 0
            running += status == "running"
            inputs += waiting
            failed += status == "failed"
    return (f"Threads observed {len(threads)} · busy {busy} · awaiting input {inputs} · failed {failed}"
            f" · running {running}"
            + (" (partial, totals unknown)" if gaps else ""))


def report(view, limit):
    if not isinstance(view, dict) or not view.get("items") or not isinstance(view.get("failures"), list):
        raise ValueError("Expected a nonempty wd.py snapshot with items and failures")
    stamp = label(view.get("generatedAt"))
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z", stamp):
        raise ValueError("Expected a UTC snapshot timestamp")
    datetime.fromisoformat(stamp)
    items = records(view["items"], "item")
    gaps = [label(gap) for gap in view["failures"]]
    lines = board(items, limit)
    observed = activity(view, items, gaps)
    return "\n".join([
        f"Snapshot · {stamp}", *lines, observed,
        preview("Snapshot gaps", [gap[:160] + ("…" if len(gap) > 160 else "") for gap in gaps]),
        "Links do not prove dispatch or execution. Verify assignments separately.",
    ])


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, allow_abbrev=False,
        epilog="Example: uv run --offline pressure.py --limit 4 < snapshot.json")
    parser.add_argument("--limit", action="append", type=int, help="known global WIP limit (1 to 100)")
    args = parser.parse_args()
    if args.limit and (len(args.limit) != 1 or not 1 <= args.limit[0] <= 100):
        parser.error("Supply one --limit from 1 to 100 or omit it if unknown")
    if sys.stdin.isatty():
        parser.error("Supply a saved wd.py snapshot on stdin")
    try:
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Snapshot exceeds 8 MiB")
        view = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid_number)
        result = report(view, args.limit[0] if args.limit else None)
    except (UnicodeError, RecursionError, json.JSONDecodeError, OSError):
        parser.error("Expected one readable UTF-8 JSON snapshot")
    except ValueError as error:
        parser.error(str(error))
    sys.stdout.reconfigure(encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main()
