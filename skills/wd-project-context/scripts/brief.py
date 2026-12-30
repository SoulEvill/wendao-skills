# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Select context for a registered checkout. No T3, provider or network service required."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if __name__ == "__main__":
    sys.dont_write_bytecode = True  # Keep the installed skill folder unchanged.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import context


def _binding(checkout, workspace=None):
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
        ],
        text=True,
        stderr=subprocess.PIPE,
        timeout=10,
        env=env,
    )
    common, current = (Path(s).resolve(strict=True) for s in out.splitlines())
    if common.name != ".git":
        raise ValueError("Expected a standard checkout or linked worktree")
    main = common.parent
    explicit = workspace if workspace is not None else os.environ.get("CONTEXT_WORKSPACE")
    path = Path(explicit) if explicit is not None else main.parent / "workspace.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing trusted workspace.json outside the product checkout")
    path = path.resolve(strict=True)
    if main in path.parents or current in path.parents:
        raise ValueError("Keep the workspace map outside product checkouts")
    rules, digest = context.inspect_map(path)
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
    return path, rules, digest


def workspace_for(checkout, workspace=None):
    return _binding(checkout, workspace)[0]


def _receipt(path, name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", name):
        raise ValueError("Use a short session name without slashes")
    return path.parent / ".local" / "sessions" / path.name / (name + ".json")


def start_session(checkout, name, task=None, *, workspace=None):
    """Create an immutable receipt with no document bodies. A second creator loses."""
    path, rules, digest = _binding(checkout, workspace)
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
    checkout, task=None, revision=None, *, workspace=None, session=None, resume=False, changed=()
):
    path, rules, digest = _binding(checkout, workspace)
    if session is not None:
        dest = _receipt(path, session)
        if dest.is_symlink() or not dest.is_file():
            raise ValueError("Unknown session. Create it on the trusted host first.")
        pin = json.loads(dest.read_bytes())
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
    result = context.load(
        path,
        changed=changed,
        use=[] if changed else ["project"],
        task=task,
        revision=revision,
        expected_map_sha256=digest,
    )
    if session is not None:
        result["session"] = session
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--workspace", type=Path, help="Trusted external map")
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--resume", action="store_true", help="Include the assigned working note")
    task.add_argument("--task", help="Explicit working note")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--session", help="Use an existing named snapshot")
    group.add_argument("--start", help="Create a new snapshot, optionally with --task")
    parser.add_argument("--changed", action="append", default=[], help="Repository-relative file")
    parser.add_argument("--revision", help="Use a full knowledge commit ID")
    parser.add_argument("--check", action="store_true", help="Print provenance only")
    parser.add_argument("--json", action="store_true")
    opts = parser.parse_args()
    try:
        if opts.start is not None:
            if opts.revision or opts.changed or opts.resume:
                parser.error("--start pins the latest revision. Use --task to assign a plan.")
            print(
                json.dumps(
                    start_session(opts.repo, opts.start, opts.task, workspace=opts.workspace),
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
    print("Knowledge", bundle["revision"])
    print("Map", bundle["workspace_sha256"])
    if bundle["unmatched"]:
        print("No matching guidance for", json.dumps(bundle["unmatched"]))
    for doc in bundle["documents"]:
        print("\n## " + doc["path"])
        if not opts.check:
            print(doc["text"].strip())


if __name__ == "__main__":
    main()
