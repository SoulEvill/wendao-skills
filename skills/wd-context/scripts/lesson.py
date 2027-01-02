# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Review, import or roll back one private lesson. Local files only, no Git operations."""
import argparse
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat


COMMON = {"version", "id", "audience", "observed", "expires", "scope", "lesson"}
FIELDS = {1: COMMON | {"source", "revision"},
          2: COMMON | {"source_type", "source_sha256", "document_name"}}
LABEL = r"[a-z0-9][a-z0-9_-]{0,63}"
LIMIT = 16384


class Once(argparse.Action):
    """Reject ambiguous inputs before any lesson file is read or changed."""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"supply {option_string} only once")
        setattr(namespace, self.dest, values)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate packet key")
    return result


def decode(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("expected a UTF-8 JSON packet") from None


def validate(raw, audience, rollback=False):
    packet = decode(raw)
    require(isinstance(packet, dict) and "version" in packet, "expected v1 fields or v2 fields")
    version = packet["version"]
    require(type(version) is int and version in FIELDS, "expected integer version 1 or 2")
    require(set(packet) == FIELDS[version], f"expected exactly the v{version} fields for this version")
    for key in FIELDS[version] - {"version"}:
        value = packet[key]
        require(isinstance(value, str) and value.strip() and value.isprintable(),
                f"expected single-line text for {key}")
    require(re.fullmatch(LABEL, packet["id"]), "invalid lesson id")
    require(re.fullmatch(LABEL, audience) and audience == packet["audience"], "wrong audience")
    if version == 1:
        require(re.fullmatch(r"[\w-]+/[\w-][\w.-]*", packet["source"], re.ASCII),
                "expected source owner/repo")
        revision = packet["revision"]
        require(re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", revision) and revision.strip("0"),
                "expected full nonzero revision")
    else:
        require(packet["source_type"] == "markdown", "expected markdown source_type")
        require(re.fullmatch(LABEL, packet["document_name"]), "expected logical document_name")
        digest = packet["source_sha256"]
        require(re.fullmatch(r"[a-f0-9]{64}", digest) and digest.strip("0"),
                "expected full nonzero source_sha256")
    try:
        observed, expires = (date.fromisoformat(packet[key]) for key in ("observed", "expires"))
    except ValueError:
        # Parser diagnostics can include the full private field.
        raise ValueError("invalid calendar day, use YYYY-MM-DD dates") from None
    require(str(observed) == packet["observed"] and str(expires) == packet["expires"],
            "use YYYY-MM-DD dates")
    today = datetime.now(timezone.utc).date()
    require(observed <= today and observed < expires, "invalid observation window")
    require(rollback or today < expires, "expired lesson")
    return packet


@contextmanager
def directory(path):
    # Walk from the root without following even an intermediate link.
    require(path.anchor == "/" and all(part.casefold() != ".git" and part != ".."
                                       for part in path.parts), "unsafe path, use absolute paths")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for part in path.parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def read_file(folder, name, limit):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "expected single-link regular file")
        data = stream.read(limit + 1)
        require(len(data) <= limit, "file too large")
        return data


def publish(store, name, data):
    # Publish only a complete file and never replace an existing entry.
    temporary = ".lesson-" + secrets.token_hex(16)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=store)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.link(temporary, name, src_dir_fd=store, dst_dir_fd=store, follow_symlinks=False)
    finally:
        os.unlink(temporary, dir_fd=store)


def run(args):
    import fcntl

    with directory(args.packet.parent) as parent:
        raw = read_file(parent, args.packet.name, LIMIT)
    digest = hashlib.sha256(raw).hexdigest()
    if args.action == "import":
        require(args.reviewed_sha256 == digest, "packet digest changed, review again")
    packet = validate(raw, args.audience, args.action == "rollback")
    # A bare ID such as "agents" can alias an instruction file on a case-insensitive volume.
    name = "lesson-" + packet["id"] + ".md"
    result = {"sha256": digest, "destination": str(args.store / name)}
    # Indent all supplied text as literal Markdown. Keep the packet out of mutation receipts.
    body = json.dumps(packet, sort_keys=True, ensure_ascii=False, indent=2).replace("\n", "\n    ")
    prefix = (f"# Private lesson (evidence only)\n\n    {body}\n\n"
              f"Packet SHA-256 `{digest}`\n\nImport ID ").encode()
    with directory(args.store) as store:
        info = os.fstat(store)
        require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
                "expected an owner-only store (0700)")
        fcntl.flock(store, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            current = read_file(store, name, LIMIT * 2)
        except FileNotFoundError:
            current = None
        if current is not None:
            require(current.startswith(prefix) and re.fullmatch(rb"[a-f0-9]{32}\n", current[len(prefix):]),
                    "lesson drift or ID conflict, preserve the existing file")
        if args.action == "review":
            return dict(result, status="new" if current is None else "duplicate", packet=packet)
        if args.action == "rollback":
            require(current is not None and hashlib.sha256(current).hexdigest() == args.receipt,
                    "missing import or mismatched receipt")
            os.unlink(name, dir_fd=store)
            return dict(result, status="rolled-back")
        if current is not None:
            return dict(result, status="duplicate")
        data = prefix + secrets.token_hex(16).encode() + b"\n"
        publish(store, name, data)
        return dict(result, status="imported", receipt=hashlib.sha256(data).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     epilog="POSIX only. See lesson.md for v1 and v2 examples.")
    actions = parser.add_subparsers(dest="action", required=True)
    for action, help_text in (("review", "inspect untrusted data and packet digest without writing"),
                              ("import", "create one reviewed Markdown file"),
                              ("rollback", "remove only the unchanged import")):
        command = actions.add_parser(action, help=help_text, allow_abbrev=False)
        command.add_argument("packet", type=Path, help="absolute path to a private JSON packet")
        command.add_argument("--store", action=Once, required=True, type=Path,
                             help="absolute private directory (0700)")
        command.add_argument("--audience", action=Once, required=True, help="expected private audience label")
        if action == "import":
            command.add_argument("--reviewed-sha256", action=Once, required=True,
                                 help="owner-approved review digest")
        if action == "rollback":
            command.add_argument("--receipt", action=Once, required=True, help="receipt from the original import")
    args = parser.parse_args()
    if os.name != "posix":
        parser.error("requires POSIX file operations")
    try:
        print(json.dumps(run(args), sort_keys=True))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
