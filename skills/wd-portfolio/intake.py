# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Read-only intake triage. Read a JSON candidate from stdin. No result authorizes work."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys
import unicodedata

ITEM_ID = re.compile(r"[A-Z][A-Z0-9-]{0,30}-[1-9][0-9]{0,10}")
STATES = ("Inbox", "Ready", "Active", "Review", "Decision", "Waiting", "Parked", "Done")
SMALL = 32 * 1024


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


def invalid_number(value):
    raise ValueError("Invalid JSON number")


def read_object(stream, limit, label):
    raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"{label} exceeds {limit} bytes")
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields, parse_constant=invalid_number)
    if not isinstance(obj, dict):
        raise ValueError(f"Expected a JSON object for {label}")
    return obj


def read_file(path, limit, label):
    if not path.is_file():
        raise ValueError(f"Supply a regular file for {label}")
    with path.open("rb") as stream:
        return read_object(stream, limit, label)


def normalized(text, field, limit):
    if (not isinstance(text, str) or not text.strip() or len(text) > limit
            or any(unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in text)):
        raise ValueError(f"Expected nonempty single-line {field} up to {limit} characters")
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def title(text):
    words = re.findall(r"[^\W_]+", normalized(text, "outcome", 800))
    if not words:
        raise ValueError("Outcome needs letters or digits")
    return "".join(words), set(words)


def records(view, field):
    rows = view.get(field)
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Expected nonempty snapshot {field}")
    return rows


def routes(view, aliases, requested):
    query = normalized(requested, "project", 96)
    names, choices = set(), []
    incomplete = False
    for row in records(view, "projects"):
        name = row.get("name")
        key = normalized(name, "project name", 96)
        unavailable = row.get("unavailable", False)
        if name in names or type(unavailable) is not bool:
            raise ValueError("Duplicate project or invalid unavailable flag")
        names.add(name)
        incomplete |= unavailable
        labels = aliases.get(name, [])
        if not isinstance(labels, list):
            raise ValueError("Expected a list of aliases per registered name")
        # Check names and aliases together so a direct spelling cannot mask a collision.
        keys = {normalized(label, "alias", 96) for label in labels}
        if query == key or query in keys:
            choices.append(name)
    if aliases.keys() - names:
        raise ValueError("Alias map includes an unregistered project")
    return choices, incomplete


def matches(view, candidate):
    wanted = candidate.get("id")
    if "id" in candidate and (not isinstance(wanted, str) or not ITEM_ID.fullmatch(wanted)):
        raise ValueError("Invalid candidate ID")
    compact, words = title(candidate.get("outcome"))
    seen = set()
    found = []
    for row in records(view, "items"):
        key, held, state = row.get("id"), row.get("held"), row.get("state")
        if (not isinstance(key, str) or not ITEM_ID.fullmatch(key) or key in seen
                or type(held) is not bool or state not in STATES):
            raise ValueError("Invalid or duplicate item ID, state or hold")
        seen.add(key)
        normalized(row.get("project"), "item project", 96)
        other, tokens = title(row.get("outcome"))
        reasons = ["id"] if key == wanted else []
        if compact == other:
            reasons.append("title")
        # Sørensen-Dice similarity over distinct words catches reordered titles.
        elif 2 * len(words & tokens) >= 0.8 * (len(words) + len(tokens)):
            reasons.append("similar")
        if reasons:
            found.append(dict(id=key, project=row["project"], state=state, held=held, reasons=reasons))
    return found


def triage(candidate, view, aliases):
    if candidate.keys() - {"project", "outcome", "id"}:
        raise ValueError("Candidate accepts only project, outcome and optional id")
    stamp, failures = view.get("generatedAt"), view.get("failures")
    if not isinstance(stamp, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z", stamp):
        raise ValueError("Expected UTC generatedAt from wd.py snapshot")
    datetime.fromisoformat(stamp)
    if not isinstance(failures, list):
        raise ValueError("Expected snapshot failures list")
    choices, unavailable = routes(view, aliases, candidate.get("project"))
    routing = "unique" if len(choices) == 1 else "ambiguous" if choices else "unknown"
    found = matches(view, candidate)
    incomplete = unavailable or bool(failures)
    stop = incomplete or bool(found) or routing != "unique"
    return dict(decision="stop" if stop else "review", authorized=False, generatedAt=stamp,
                routing=routing, project=choices[0] if routing == "unique" else None,
                choices=choices, incomplete=incomplete, matches=found)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, allow_abbrev=False,
        epilog="Example: uv run --offline intake.py --snapshot snapshot.json < candidate.json",
    )
    parser.add_argument("--snapshot", type=Path, action="append", required=True,
                        help="Trusted wd.py snapshot with registered projects")
    parser.add_argument("--aliases", type=Path, action="append", default=[],
                        help="Trusted JSON map of registered names to alias lists")
    args = parser.parse_args()
    if len(args.snapshot) != 1 or len(args.aliases) > 1 or sys.stdin.isatty():
        parser.error("Supply one snapshot, at most one alias map and a candidate on stdin")
    try:
        candidate = read_object(sys.stdin.buffer, SMALL, "candidate")
        view = read_file(args.snapshot[0], 8 * 1024 * 1024, "snapshot")
        aliases = read_file(args.aliases[0], SMALL, "aliases") if args.aliases else {}
        report = triage(candidate, view, aliases)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        parser.error("Expected one UTF-8 JSON object per input")
    except OSError:
        parser.error("Could not read intake inputs")
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(report))
    return 1 if report["decision"] == "stop" else 0


if __name__ == "__main__":
    sys.exit(main())
