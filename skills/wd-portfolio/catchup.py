# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Show owner attention and changes in one saved wd.py snapshot from stdin. Offline, read-only."""
import argparse
from datetime import datetime
import json
import re
import sys
import unicodedata

MAX_BYTES = 8 * 1024 * 1024
ITEM_ID = re.compile(r"[A-Z][A-Z0-9-]{0,30}-[1-9][0-9]{0,10}")
STATES = ("Decision", "Active", "Review", "Waiting", "Ready", "Inbox", "Parked", "Done")


def timestamp(value, field):
    # fromisoformat alone accepts arbitrary separators and normalizes offset minutes.
    if isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]{1,6})?)?"
        r"(Z|[+-][0-9]{2}:[0-5][0-9])", value
    ):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    raise ValueError(f"{field} needs an ISO timestamp with Z or a numeric offset")


def records(value, field):
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise ValueError(f"Expected a list of {field} records")
    return value


def line(value):
    if not isinstance(value, str) or not value.strip() or any(
        c not in "\u200c\u200d" and unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        for c in value
    ):
        raise ValueError("Expected nonempty single-line snapshot text")
    return value


def revision(row):
    number = row.get("revision")
    if type(number) is not int or number < 1:
        raise ValueError("Invalid revision")
    return number


def roadmap_blocks(roadmap):
    blocks = {}
    for track in records(roadmap, "roadmap"):
        for phase in records(track.get("phases"), "phase"):
            for task in records(phase.get("tasks"), "task"):
                key, ids = line(task.get("id")), task.get("blockers")
                if key in blocks or not isinstance(ids, list) or any(
                    not ITEM_ID.fullmatch(line(i)) for i in ids
                ):
                    raise ValueError("Invalid roadmap blockers")
                blocks[key] = ids
    return blocks


def evidence_since(row, since, end):
    # A report can arrive after a hold or closure without updating the item.
    seen, events = set(), []
    for fact in records(row.get("evidence"), "evidence"):
        event = line(fact.get("id"))
        number = revision(fact)
        at = timestamp(fact.get("at"), "evidence.at")
        if (fact.get("item") != row["id"] or event in seen or number > row["revision"]
                or at > end):
            raise ValueError("Invalid evidence binding, duplicate event or time after snapshot")
        seen.add(event)
        summary = line(fact.get("summary"))
        if at > since:
            label = "earlier revision " if number < row["revision"] else ""
            events.append((at, f"  Evidence {fact['at']} · {event} · {label}r{number} · {summary}"))
    return [text for _, text in sorted(events, reverse=True)]


def report(view, checkpoint):
    since = timestamp(checkpoint, "--since")
    if not isinstance(view, dict) or not view.get("items") or not isinstance(view.get("failures"), list):
        raise ValueError("Expected a nonempty wd.py snapshot with items and failures")
    end = timestamp(view.get("generatedAt"), "generatedAt")
    if since > end:
        raise ValueError("--since is later than the snapshot")
    gaps = [line(gap) for gap in view["failures"]]
    blocks = roadmap_blocks(view.get("roadmap", []))
    seen, attention, changes = set(), [], []
    for row in records(view["items"], "item"):
        key, state, held = line(row.get("id")), row.get("state"), row.get("held")
        if (not ITEM_ID.fullmatch(key) or key in seen or state not in STATES
                or type(held) is not bool):
            raise ValueError("Invalid item ID, duplicate item, state or hold")
        seen.add(key)
        updated = timestamp(row.get("updatedAt"), "updatedAt")
        if updated > end:
            raise ValueError(f"{key} updated after snapshot")
        title = (f"{key} r{revision(row)} · {state} · {line(row.get('project'))} · "
                 f"{line(row.get('owner'))} · {line(row.get('outcome'))}")
        action = "  Next · " + line(row.get("next"))
        flags = []
        if held:
            flags.append("  HOLD · " + line(row.get("reason")))
        if blocks.get(key):
            flags.append("  Blocked by " + ", ".join(blocks[key]))
        if flags or state in ("Decision", "Waiting"):
            attention.extend([title, *flags, action])
        events = evidence_since(row, since, end)
        if updated > since or events:
            detail = f"Updated {row['updatedAt']}" if updated > since else "Evidence only"
            changes.extend([title + " · " + detail, *events, action])

    if blocks.keys() - seen:
        raise ValueError("Unknown roadmap item")
    if seen - blocks.keys():
        gaps.append("Roadmap blockers unavailable for some items")
    return "\n".join([
        f"Owner checkpoint (exclusive) · {checkpoint}",
        f"Snapshot (inclusive) · {view['generatedAt']}",
        "No acknowledgment recorded or inferred. Checkpoint unchanged.",
        "Incomplete history · Only the latest item state and supplied evidence are available.",
        *(f"GAP · {gap}" for gap in gaps),
        "", "Current decisions, holds and blocks (regardless of age)",
        *(attention or ["None visible in this snapshot."]),
        "", "Changes since checkpoint",
        *(changes or ["No changes visible in this interval."]),
    ])


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


def invalid_number(value):
    raise ValueError(f"Invalid JSON number {value}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description=__doc__, allow_abbrev=False,
        epilog="Example: uv run --offline catchup.py --since 2026-12-01T09:00:00-08:00 < snapshot.json",
    )
    parser.add_argument("--since", required=True, action="append",
                        help="Exclusive owner checkpoint with Z or ±HH:MM")
    args = parser.parse_args()
    if len(args.since) != 1:
        parser.error("Provide exactly one --since checkpoint")
    if sys.stdin.isatty():
        parser.error("Supply a saved wd.py snapshot on stdin")
    try:
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Snapshot exceeds 8 MiB")
        view = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields,
                          parse_constant=invalid_number)
        print(report(view, args.since[0]))
    except (UnicodeError, RecursionError, json.JSONDecodeError):
        parser.error("Expected a single UTF-8 JSON snapshot")
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
