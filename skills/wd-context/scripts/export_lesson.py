# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Emit one reviewed synthetic Markdown lesson as a v2 JSON packet on stdout."""
import argparse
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

TEMPLATE = {
    "id": "parser-evidence",
    "audience": "example-team",
    "document_name": "example-parser-report",
    "evidence": "parser-head-b",
    "owner": "release-owner",
    "decision": "hold",
    "next_step": "inspect-b-check-record",
}
FIELDS = set(TEMPLATE) | {"synthetic", "source_sha256", "observed", "expires"}
SOURCE_LIMIT = 1024 * 1024


def read(path, limit):
    with lesson.directory(path.parent) as folder:
        return lesson.read_file(folder, path.name, limit)


def export(source, fields, reviewed_sha256):
    raw = read(fields, lesson.LIMIT)
    lesson.require(hashlib.sha256(raw).hexdigest() == reviewed_sha256,
                   "fields digest changed, review again")
    data = lesson.decode(raw)
    lesson.require(isinstance(data, dict) and set(data) == FIELDS, "expected exact export fields")
    lesson.require(data["synthetic"] is True, "requires synthetic evidence")
    for key, value in TEMPLATE.items():
        lesson.require(data[key] == value, f"expected synthetic template value for {key}")
    for key in ("observed", "expires"):
        lesson.require(isinstance(data[key], str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", data[key]),
                       f"expected YYYY-MM-DD for {key}")

    # Only the digest crosses from the source into the packet.
    content = read(source, SOURCE_LIMIT)
    lesson.require(content.strip() and b"\0" not in content, "expected nonempty Markdown")
    try:
        content.decode("utf-8")
    except UnicodeError:
        raise ValueError("expected UTF-8 Markdown") from None
    digest = hashlib.sha256(content).hexdigest()
    lesson.require(data["source_sha256"] == digest, "source digest changed, review again")

    packet = {key: data[key] for key in ("id", "audience", "document_name", "observed", "expires")}
    packet.update(version=2, source_type="markdown", source_sha256=digest,
                  scope="Synthetic parser release evidence",
                  lesson=("Parser head is B. A and B have the same tree. "
                          "The earlier green hosted matrix and review cover A. "
                          "Only A has a test record. A report naming B leaves B's CI and review unknown. "
                          "Live installation is unknown. Delivery is held. The release owner decides. "
                          "The reviewer is authorized only for a read-only inspection of B's exact "
                          "check record and local reporting of gaps."))
    result = json.dumps(packet, sort_keys=True)
    lesson.validate(result.encode(), data["audience"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     epilog="POSIX only. See export_lesson.md for the reviewed template.")
    parser.add_argument("source", type=Path, help="absolute path to synthetic Markdown")
    parser.add_argument("--fields", action=lesson.Once, type=Path, required=True,
                        help="absolute path to reviewed JSON fields including source_sha256")
    parser.add_argument("--reviewed-sha256", action=lesson.Once, required=True,
                        help="approved SHA-256 of the fields file")
    args = parser.parse_args()
    if os.name != "posix":
        parser.error("requires POSIX file operations")
    try:
        print(export(args.source, args.fields, args.reviewed_sha256))
    except OSError:
        parser.error("cannot read input, check permissions and physical paths without links")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
