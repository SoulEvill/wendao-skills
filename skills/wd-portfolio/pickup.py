# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Compare one handoff on stdin with independent local evidence. No reservation or write."""
import argparse
import json
from pathlib import Path
import re
import sys
import time

MAX_BYTES = 32768
MAX_AGE = 300
FIELDS = ("version", "id", "project", "workspace_sha256", "head", "owner", "revision",
          "state", "held", "from_agent", "to_agent", "scope")


class Refusal(ValueError):
    """Only fixed diagnostics may reach the caller."""


def require(condition, message):
    if not condition:
        raise Refusal(message)


def unique(pairs):
    data = {}
    for key, value in pairs:
        require(key not in data, "Duplicate JSON key")
        data[key] = value
    return data


def read(stream):
    raw = stream.read(MAX_BYTES + 1)
    require(len(raw) <= MAX_BYTES, "Input exceeds 32 KiB")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def fields(data, names, source):
    require(isinstance(data, dict) and data.keys() == set(names),
            f"Missing or unexpected {source} fields")
    require(type(data["version"]) is int and data["version"] == 1,
            f"Expected {source} version 1")


def path_ok(path):
    return (isinstance(path, str) and path.isprintable() and len(path) <= 512
            and not any(c in path for c in "\\:*?[]")
            and all(part == part.strip() and part.casefold() not in ("", ".", "..", ".git")
                    for part in path.split("/")))


def check(handoff, current, workspace, agent, head, now):
    fields(workspace, ("version", "project", "workspace_sha256", "binding", "route_cases",
                       "knowledge"), "workspace check")
    require(workspace["binding"] == "verified" and workspace["knowledge"] == "unverified"
            and type(workspace["route_cases"]) is int and workspace["route_cases"] >= 0,
            "Expected a successful wd-workspace check")
    fields(current, (*FIELDS, "observed_at", "writers"), "observation")
    fields(handoff, FIELDS, "handoff")
    stamp = current["observed_at"]
    require(type(stamp) is int and 0 <= now - stamp <= MAX_AGE,
            "Stale, future or invalid observation. Refresh all evidence")
    require(current["writers"] == [], "Require an explicit empty writer list")
    require(current["held"] is False and current["state"] in ("Active", "Review"),
            "Require an unheld Active or Review item")
    require(type(current["revision"]) is int and 1 <= current["revision"] < 2**53,
            "Invalid item revision")
    for key, pattern in (("id", r"[A-Z][A-Z0-9-]{0,30}-[1-9][0-9]{0,10}"),
                         ("workspace_sha256", r"[0-9a-f]{64}"),
                         ("head", r"[0-9a-f]{40}(?:[0-9a-f]{24})?"),
                         ("from_agent", r"[A-Za-z0-9_:.%-]{1,220}"),
                         ("to_agent", r"[A-Za-z0-9_:.%-]{1,220}")):
        value = current[key]
        require(isinstance(value, str) and re.fullmatch(pattern, value), f"Invalid {key}")
    for key in ("project", "owner"):
        value = current[key]
        require(isinstance(value, str) and value.isprintable() and value == value.strip()
                and 0 < len(value) <= 96, f"Invalid {key}")
    require(current["head"] == head and head.strip("0"), "Check the receiving checkout HEAD")
    require(current["project"] == workspace["project"]
            and current["workspace_sha256"] == workspace["workspace_sha256"],
            "Workspace identity mismatch")
    require(current["to_agent"] == agent and current["from_agent"] != agent,
            "Wrong recipient or self-handoff")
    scope = current["scope"]
    require(isinstance(scope, list) and 1 <= len(scope) <= 128
            and all(path_ok(path) for path in scope) and len(set(scope)) == len(scope),
            "Expected distinct repository-relative files in scope")
    for key in FIELDS:
        expected = current[key]
        require(type(handoff[key]) is type(expected) and handoff[key] == expected,
                f"Handoff mismatch on {key}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     epilog="See pickup.md for the JSON contract and examples.")
    parser.add_argument("--workspace-check", type=Path, required=True,
                        help="fresh trusted wd-workspace check JSON file")
    parser.add_argument("--current", type=Path, required=True,
                        help="independent observation JSON file, at most 300 seconds old")
    parser.add_argument("--agent", required=True, help="receiving agent's unique attempt ID")
    parser.add_argument("--head", required=True, help="full HEAD observed in the receiving checkout")
    args = parser.parse_args()
    try:
        handoff = read(sys.stdin.buffer)
        with args.workspace_check.open("rb") as stream:
            workspace = read(stream)
        with args.current.open("rb") as stream:
            current = read(stream)
        check(handoff, current, workspace, args.agent, args.head, int(time.time()))
    except Refusal as error:
        parser.exit(2, f"Pickup refused. {error}\n")
    except (ValueError, RecursionError, OSError):
        parser.exit(2, "Pickup refused. Supply readable UTF-8 JSON inputs\n")
    print("Handoff and observation match. No ownership acquired.")


if __name__ == "__main__":
    main()
