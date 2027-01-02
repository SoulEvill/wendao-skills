# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Select context for a registered checkout. No T3, provider or network service required."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

if __name__ == "__main__":
    sys.dont_write_bytecode = True  # Keep the installed skill folder unchanged.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import context

PUBLIC_TOPICS = {"support": "support.md", "recommendations": "upstream-skills.md"}


def _outside_git(folder, label):
    # Check for worktrees without following links or querying a knowledge source.
    for directory in (folder, *folder.parents):
        try:
            (directory / ".git").lstat()
        except FileNotFoundError:
            continue
        raise ValueError(f"Keep {label} outside Git checkouts")


def _check_pin_parent(pin, env):
    # Only the immediate operator directory may itself be a Git root.
    _outside_git(pin.parent.parent, "the map pin")
    marker = pin.parent / ".git"
    try:
        info = marker.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("Keep the map pin outside linked Git worktrees")

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-c", "core.fsmonitor=false",
             "-C", str(pin.parent), "--git-dir=.git", *args],
            env=dict(env, GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0"),
            stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=10,
        )

    # Include staged deletions, but allow a newly initialized operator repository.
    tree = ["--with-tree=HEAD"] if git("rev-parse", "--revs-only", "HEAD").strip() else []
    if git("ls-files", "-z", *tree, "--", ":(literal,icase)" + pin.name):
        raise ValueError("Keep the map pin untracked in the operator repository")


def _map_pin(main, env):
    """Only the operator's primary checkout layout can supply this optional pin."""
    pin = main.parent / f"workspace.{main.name}.json.sha256"
    try:
        info = pin.lstat()
    except FileNotFoundError:
        return None
    _check_pin_parent(pin, env)
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or os.name != "posix"
            or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) not in (0o400, 0o600)):
        raise ValueError("Expected an owner-only regular map pin without links")
    with pin.open("rb") as stream:
        raw = stream.read(66)
    if not re.fullmatch(rb"[0-9a-f]{64}\n?", raw):
        raise ValueError("Expected one lowercase SHA-256 map fingerprint")
    return raw[:64].decode("ascii")


def _binding(checkout, workspace=None, expect_map=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    out = subprocess.check_output(
        [
            "git",
            "-C",
            str(checkout),
            "rev-parse",
            "--path-format=absolute",
            "--git-common-dir",
            "--show-toplevel",
            "--absolute-git-dir",
        ],
        text=True,
        stderr=subprocess.PIPE,
        timeout=10,
        env=env,
    )
    common, current, gitdir = (Path(s).resolve(strict=True) for s in out.splitlines())
    if common.name != ".git":
        raise ValueError("Expected a standard checkout or linked worktree")
    main = common.parent
    if not current.samefile(main):
        # A stale .git file can point at a reused worktree ID in a different repository.
        backlink = gitdir / "gitdir"
        if not backlink.is_file():
            raise ValueError("Missing Git worktree registration")
        registered = gitdir / os.fsdecode(backlink.read_bytes().rstrip(b"\r\n"))
        if (registered.name != ".git" or not registered.is_file()
                or not registered.parent.samefile(current)):
            raise ValueError("Stale Git worktree registration")
    explicit = workspace if workspace is not None else os.environ.get("CONTEXT_WORKSPACE")
    if explicit is not None:
        path = Path(explicit)
    else:
        path = main.parent / f"workspace.{main.name}.json"
        try:
            # lstat sees dangling links so only an absent entry selects the default.
            if path.lstat().st_nlink != 1:
                raise ValueError("Expected a regular named map without hard links")
        except FileNotFoundError:
            path = main.parent / "workspace.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or invalid trusted workspace map outside the product checkout")
    path = path.resolve(strict=True)
    if main in path.parents or current in path.parents:
        raise ValueError("Keep the workspace map outside product checkouts")
    rules, digest = context.inspect_map(path)
    for approved in (_map_pin(main, env), expect_map, os.environ.get("CONTEXT_EXPECT_MAP")):
        if approved is not None and digest != approved:
            raise ValueError("Workspace fingerprint changed")
    if "checkout" in rules:
        target = path.parent / rules["checkout"]
        matches = target.is_dir() and not target.is_symlink() and target.samefile(main)
    else:
        # The zero-config layout is exactly <workspace>/<project-name>.
        # Reject ambiguous siblings on case-sensitive volumes.
        slug = rules["project"].split("/")[-1].casefold()
        siblings = [p for p in path.parent.iterdir() if p.name.casefold() == slug]
        matches = len(siblings) == 1 and not siblings[0].is_symlink() and siblings[0].samefile(main)
    if not matches:
        raise ValueError("Workspace belongs to a different project")
    if "CONTEXT_SESSION_DIR" in os.environ:
        state = Path(os.environ["CONTEXT_SESSION_DIR"])
        if not state.is_absolute() or not state.is_dir() or state.resolve() != state:
            raise ValueError("Use a real absolute private session directory")
        excluded = [main, current]
        entries = subprocess.check_output(
            ["git", "-C", str(checkout), "worktree", "list", "--porcelain", "-z"],
            env=env, timeout=10, stderr=subprocess.PIPE,
        )
        excluded.extend(Path(os.fsdecode(item[9:])).resolve() for item in entries.split(b"\0")
                        if item.startswith(b"worktree "))
        if "git" in rules["source"]:
            excluded.append(Path(os.path.normpath(path.parent / rules["source"]["git"])))
        if any(state.is_relative_to(root) for root in excluded):
            raise ValueError("Keep session state outside product and knowledge checkouts")
        _outside_git(state, "session state")
        if os.name == "posix" and (state.stat().st_uid != os.geteuid() or state.stat().st_mode & 0o077):
            raise ValueError("Use an owner-only session directory")
    return path, rules, digest


def workspace_for(checkout, workspace=None):
    return _binding(checkout, workspace)[0]


def _receipt(path, name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", name):
        raise ValueError("Use a short session name without slashes")
    if "CONTEXT_SESSION_DIR" in os.environ:
        root = Path(os.environ["CONTEXT_SESSION_DIR"])
        folder = root / hashlib.sha256(os.fsencode(path)).hexdigest()
    else:
        folder = path.parent / ".local" / "sessions" / path.name
    if folder.resolve() != folder:
        raise ValueError("Linked session directory")
    return folder / (name + ".json")


def start_session(checkout, name, task=None, *, workspace=None, expect_map=None):
    """Create an immutable receipt with no document bodies. A second creator loses."""
    path, rules, digest = _binding(checkout, workspace, expect_map)
    dest = _receipt(path, name)
    if task is not None and task not in rules.get("tasks", {}):
        raise ValueError("Unknown or closed task")
    result = context.load(path, use=["project"], expected_map_sha256=digest)
    receipt = dict(
        version=context.VERSION,
        project=rules["project"],
        workspace_sha256=digest,
        revision=result["revision"],
        task=task,
        session=name,
    )
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=dest.parent, encoding="utf8") as temp:
        json.dump(receipt, temp, indent=2)
        temp.flush()
        try:
            os.link(temp.name, dest)
        except FileExistsError:
            raise ValueError("Session already exists. Reuse it or choose another name.") from None
    return receipt


def read(
    checkout, task=None, revision=None, *, workspace=None, session=None, resume=False, changed=(),
    preview=False, expect_map=None, area=None,
):
    path, rules, digest = _binding(checkout, workspace, expect_map)
    if session is not None:
        dest = _receipt(path, session)
        if dest.is_symlink() or not dest.is_file():
            raise ValueError("Unknown session. Create it on the trusted host first.")
        pin = json.loads(dest.read_bytes(), object_pairs_hook=context._unique)
        if (
            not isinstance(pin, dict)
            or pin.get("session") != session
            or type(pin.get("version")) is not int
            or pin["version"] != context.VERSION
            or pin.get("project") != rules["project"]
            or not pin.get("revision")
        ):
            raise ValueError("Invalid session receipt")
        if pin.get("workspace_sha256") != digest:
            raise ValueError("Workspace map changed. Review and start a new session.")
        if revision is not None and revision != pin["revision"]:
            raise ValueError("Revision conflicts with the session")
        revision = pin["revision"]
        if task is not None and task != pin["task"]:
            raise ValueError("Task conflicts with the session")
        if resume:
            if pin["task"] is None:
                raise ValueError("This session has no working note")
            task = pin["task"]
    elif resume:
        task = "continue"
    if isinstance(changed, (str, bytes, dict)):
        raise ValueError("Use a sequence of changed paths")
    changed = tuple(changed)
    if area is not None and (changed or task is not None or resume):
        raise ValueError("Read a named area separately from changed paths and working notes")
    select = context.preview if preview else context.load
    result = select(
        path,
        changed=changed,
        use=[] if changed else [area if area is not None else "project"],
        task=task,
        # Explicit areas can include policy. Resolve the current approved ref once,
        # then require a supplied/session pin to match it before returning any body.
        revision=None if area is not None else revision,
        expected_map_sha256=digest,
    )
    if area is not None and not preview and revision is not None and revision != result["revision"]:
        raise ValueError("Named area requires the current knowledge revision. Review and re-pin.")
    if session is not None:
        result["session"] = session
    if expect_map is not None or "CONTEXT_EXPECT_MAP" in os.environ:
        result["changed"] = sorted(set(changed))
    return result


def compare_public(checkout, area, *, workspace=None, expect_map=None):
    """Compare just the opted-in copy at the current local ref, without loading policy."""
    path, rules, _ = _binding(checkout, workspace, expect_map)
    source = rules["source"]
    if "git" not in source:
        raise ValueError("Public comparison requires local Git knowledge")
    filename = PUBLIC_TOPICS[area]
    copy = "packs/global/" + filename
    route = rules["areas"].get(area)
    if not route or route["on"] or copy not in route["docs"]:
        raise ValueError("Public topic requires a registered explicit-only area and copy")
    topic = Path(__file__).resolve().parents[1] / "references/global" / filename
    if topic.resolve(strict=True) != topic or not topic.is_file():
        raise ValueError("Expected a regular bundled topic")
    public = topic.read_bytes()
    reader = context._Git(path.parent / source["git"], source["ref"], None)
    accepted = reader.read(copy, context.MAX_BYTES, missing_ok=True)
    report = dict(area=area, revision=reader.revision, status="missing",
                  public_sha256=hashlib.sha256(public).hexdigest(), accepted_sha256=None)
    if accepted is not None:
        report["status"] = "identical" if accepted == public else "changed"
        report["accepted_sha256"] = hashlib.sha256(accepted).hexdigest()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--workspace", type=Path, help="Trusted external map")
    parser.add_argument("--expect-map", help="Require the approved map SHA-256 and bind changed paths")
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--resume", action="store_true", help="Include the assigned working note")
    task.add_argument("--task", help="Explicit working note")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--session", help="Use an existing named snapshot")
    group.add_argument("--start", help="Create a new snapshot, optionally with --task")
    parser.add_argument("--changed", action="append", default=[], help="Repository-relative file")
    parser.add_argument("--area", help="Only this named area of the approved map")
    parser.add_argument("--revision", help="Use a full knowledge commit ID")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Load documents and omit their text")
    mode.add_argument("--preview", action="store_true", help="Explain selection without knowledge access")
    mode.add_argument("--compare-public", choices=PUBLIC_TOPICS,
                      help="Compare one bundled topic with its registered local Git copy (JSON only)")
    parser.add_argument("--json", action="store_true")
    opts = parser.parse_args()
    try:
        if opts.compare_public:
            selectors = (opts.start, opts.session, opts.task, opts.revision, opts.area)
            if opts.resume or opts.changed or any(x is not None for x in selectors):
                parser.error("--compare-public uses only the current local topic")
            print(json.dumps(compare_public(opts.repo, opts.compare_public,
                                            workspace=opts.workspace, expect_map=opts.expect_map)))
            return
        if opts.start is not None:
            if opts.preview:
                parser.error("--preview cannot create a session")
            if opts.revision or opts.changed or opts.resume or opts.area is not None:
                parser.error("--start pins the latest revision. Use --task to assign a plan.")
            print(
                json.dumps(
                    start_session(opts.repo, opts.start, opts.task, workspace=opts.workspace,
                                  expect_map=opts.expect_map),
                    indent=2,
                )
            )
            return
        bundle = read(
            opts.repo,
            opts.task,
            opts.revision,
            workspace=opts.workspace,
            session=opts.session,
            resume=opts.resume,
            changed=opts.changed,
            area=opts.area,
            preview=opts.preview,
            expect_map=opts.expect_map,
        )
    except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError) as exc:
        detail = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        parser.exit(2, "Brief unavailable. " + detail + "\n")
    if opts.json:
        if opts.check:
            for doc in bundle["documents"]:
                del doc["text"]
        print(json.dumps(bundle, indent=2))
        return
    print("Project", bundle["project"])
    if opts.session:
        print("Session", opts.session)
    if opts.preview:
        print("Preview · knowledge unverified · map", bundle["workspace_sha256"][:12])
    else:
        print("Knowledge", bundle["revision"])
        print("Map", bundle["workspace_sha256"])
    if bundle["unmatched"]:
        print("No matching guidance for", json.dumps(bundle["unmatched"]))
    for doc in bundle["documents"]:
        if opts.preview:
            print(doc["path"])
            for why in doc["why"]:
                if "task" in why:
                    print("  Task", why["task"])
                else:
                    print(" ", why["area"], "·", why["example"] or "explicit area")
            continue
        print("\n## " + doc["path"])
        if not opts.check:
            print(doc["text"].strip())


if __name__ == "__main__":
    main()
