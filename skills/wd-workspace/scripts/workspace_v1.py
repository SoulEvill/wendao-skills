# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Generated with scripts/build_workspace_contract.py. Edit the catalog reader."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess


VERSION = 1


MAX_DOCUMENTS = 12


MAX_BYTES = 32768


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _path(path):
    _check(
        isinstance(path, str)
        and all(
            part not in ("", ".", "..") and part.casefold() != ".git" for part in path.split("/")
        )
        and "\\" not in path
        and path.isprintable()
        and not re.match(r"^[A-Za-z]:", path),
        "Expected a repository-relative path",
    )
    return path


def _id(value):
    _check(
        isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", value),
        "Expected a full Git object ID",
    )
    return value


def _repo_name(repo):
    _check(
        isinstance(repo, str)
        and re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repo)
        and not repo.endswith(("/.", "/..")),
        "Bad GitHub owner/repository",
    )


def _label(value):
    return isinstance(value, str) and value.strip() and value.isprintable()


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        _check(key not in obj, "Duplicate workspace key")
        obj[key] = value
    return obj


def _document(path, folder):
    _check(
        _path(path).startswith(folder + "/") and path.endswith((".md", ".txt")),
        f"Expected a Markdown or text document under {folder}/",
    )


def _parse(raw):
    cfg = json.loads(raw, object_pairs_hook=_unique)
    keys = {"project", "source", "areas"}
    _check(
        isinstance(cfg, dict) and keys <= set(cfg) <= keys | {"tasks", "version", "checkout"},
        "Expected project, source and areas, with optional version, checkout and tasks",
    )
    version = cfg.get("version", VERSION)
    _check(type(version) is int and version == VERSION, "Unsupported workspace version")
    if "checkout" in cfg:
        _check(_label(cfg["checkout"]), "Invalid checkout path")
    _check(_label(cfg["project"]), "Expected a project name")
    source = cfg["source"]
    _check(
        isinstance(source, dict) and set(source) in ({"git", "ref"}, {"github", "ref"}),
        "Choose one knowledge source with a ref",
    )
    if "git" in source:
        _check(_label(source["git"]), "Expected a Git checkout path")
    else:
        _repo_name(source["github"])
    ref = _path(source["ref"])
    _check(
        not ref.startswith("-")
        and not ref.endswith(".")
        and ".." not in ref
        and "@{" not in ref
        and ref != "@"
        and not any(c in ref for c in " ~^:?*[")
        and all(not p.startswith(".") and not p.endswith(".lock") for p in ref.split("/")),
        "Expected a Git ref",
    )
    _check(isinstance(cfg["areas"], dict), "Expected named areas")
    for name, area in cfg["areas"].items():
        _check(
            _label(name)
            and isinstance(area, dict)
            and set(area) == {"on", "docs"}
            and isinstance(area["on"], list)
            and isinstance(area["docs"], list)
            and area["docs"],
            "Each area requires on and docs lists with at least one document",
        )
        for pattern in area["on"]:
            _check(isinstance(pattern, str), "Expected a file or directory path")
            _path(pattern.removesuffix("/"))
        for path in area["docs"]:
            _document(path, "packs")
    tasks = cfg.get("tasks", {})
    _check(isinstance(tasks, dict), "Expected a task mapping")
    for task, path in tasks.items():
        _check(_label(task), "Expected a task name")
        _document(path, "work")
    return cfg


def inspect_map(workspace):
    """Read the map and its fingerprint together without touching the source."""
    raw = Path(workspace).read_bytes()
    return _parse(raw), hashlib.sha256(raw).hexdigest()


def _select(cfg, digest, changed, explicit, task):
    paths = sorted({_path(p) for p in changed})
    chosen, matched = {}, set()
    for key, area in cfg["areas"].items():
        patterns = area["on"]
        hits = set()
        for pattern in patterns:
            hits.update(
                p
                for p in paths
                if (p.startswith(pattern) if pattern.endswith("/") else p == pattern)
            )
        matched.update(hits)
        if hits or key in explicit:
            reason = {"area": key, "example": min(hits) if hits else None}
            for file in dict.fromkeys(area["docs"]):
                chosen.setdefault(file, []).append(reason)
    if task is not None:
        chosen[cfg["tasks"][task]] = [{"task": task}]
    _check(len(chosen) <= MAX_DOCUMENTS, "Too many documents. Split the review by area.")
    return {
        "project": cfg["project"],
        "version": VERSION,
        "workspace_sha256": digest,
        "revision": None,
        "documents": [{"path": path, "why": why} for path, why in chosen.items()],
        "unmatched": sorted(set(paths) - matched),
    }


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
    rules, digest = inspect_map(path)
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
