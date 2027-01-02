# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Verify one imported lesson against a trusted Markdown receipt, without its packet."""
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


def verify(args):
    lesson.require(re.fullmatch(lesson.LABEL, args.id), "invalid lesson id")
    lesson.require(re.fullmatch(r"[a-f0-9]{64}", args.receipt), "expected a SHA-256 receipt")
    with lesson.directory(args.root / "packs" / "lessons") as store:
        data = lesson.read_file(store, f"lesson-{args.id}.md", lesson.LIMIT * 2)
    digest = hashlib.sha256(data).hexdigest()
    lesson.require(digest == args.receipt, "file differs from the reviewed receipt")

    # The packet hash covers the original JSON formatting, which the import discards.
    match = re.fullmatch(
        rb"# Private lesson \(evidence only\)\n\n    (\{.*\})\n\n"
        rb"Packet SHA-256 `[a-f0-9]{64}`\n\nImport ID [a-f0-9]{32}\n", data, re.DOTALL,
    )
    lesson.require(match, "invalid imported Markdown")
    body = match[1]
    try:
        packet = lesson.validate(body, args.audience, rollback=False)
    except ValueError as exc:
        # A parser exception can contain arbitrary private field values.
        if str(exc) in {"expired lesson", "wrong audience", "invalid observation window"}:
            raise
        raise ValueError("invalid imported lesson") from None
    lesson.require(packet["id"] == args.id, "wrong lesson id")
    rendered = json.dumps(packet, sort_keys=True, ensure_ascii=False, indent=2)
    lesson.require(rendered.replace("\n", "\n    ").encode() == body, "invalid Markdown formatting")
    return {"status": "verified", "receipt": digest}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     epilog="POSIX only. See readback.md for examples.")
    parser.add_argument("--root", action=lesson.Once, required=True, type=Path,
                        help="absolute physical root containing packs/lessons")
    parser.add_argument("--id", action=lesson.Once, required=True, help="expected lesson id")
    parser.add_argument("--audience", action=lesson.Once, required=True, help="expected private audience label")
    parser.add_argument("--receipt", action=lesson.Once, required=True,
                        help="trusted SHA-256 of the full imported Markdown")
    args = parser.parse_args()
    if os.name != "posix":
        parser.error("requires POSIX file operations")
    try:
        print(json.dumps(verify(args), sort_keys=True))
    except FileNotFoundError:
        parser.error("missing packs/lessons directory or lesson file")
    except OSError:
        parser.error("unsafe or unreadable destination, use physical paths without links")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
