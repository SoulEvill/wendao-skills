# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Read selected Markdown or text at one Git commit. Trusted host process only.

The host supplies a workspace and optional area, task or revision overrides.
Untrusted PRs contribute code paths only. No automatic imports, writes or search.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import quote

__all__ = ["load", "preview", "validate", "inspect_map"]

VERSION = 1
MAX_BYTES = 32768
MAX_DOCUMENTS = 12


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


def _run(*args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GH_PROMPT_DISABLED="1")
    if args[0] == "git":
        env.update(GIT_ALLOW_PROTOCOL="", GIT_GRAFT_FILE=os.devnull)
    return subprocess.run(
        args,
        check=True,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=25,
    ).stdout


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


def validate(workspace):
    """Return the parsed workspace after validation. Never contacts a source."""
    return inspect_map(workspace)[0]


def _api(repo, endpoint):
    _repo_name(repo)
    return json.loads(
        _run("gh", "api", "--hostname", "github.com", "repos/" + repo + "/" + endpoint)
    )


def _pr(repo, number):
    """Collect a complete path set without using PR text or executing PR code."""
    _check(type(number) is int and number > 0, "Invalid PR number")
    endpoint = f"pulls/{number}"

    def state():
        item = _api(repo, endpoint)
        return (_id(item["base"]["sha"]), _id(item["head"]["sha"]), item["changed_files"])

    base, head, count = state()
    _check(
        type(count) is int and 0 < count <= 3000,
        "Need a complete diff from a trusted host for this PR",
    )
    files = []
    for page in range(1, (count + 99) // 100 + 1):
        files.extend(_api(repo, f"{endpoint}/files?per_page=100&page={page}"))
    _check(
        len(files) == count == len({f["filename"] for f in files})
        and state() == (base, head, count),
        "Incomplete or changing PR. Retry.",
    )
    paths = [f["filename"] for f in files]
    paths += [f["previous_filename"] for f in files if f["status"] == "renamed"]
    return paths, {"number": number, "base": base, "head": head}


class _Git:
    def __init__(self, folder, ref, revision):
        self.folder = str(folder.resolve(strict=True))
        _check(
            Path(self.folder, ".git").exists()
            and not self.git("rev-parse", "--show-prefix").strip(),
            "Expected the root of a local Git checkout",
        )
        self.revision = _id(
            self.git("rev-parse", "--verify", "--end-of-options", (revision or ref) + "^{commit}")
            .decode()
            .strip()
        )

        _check(revision is None or self.revision == revision, "Expected a commit, got a tag")

    def git(self, *args):
        return _run("git", "--no-replace-objects", "--literal-pathspecs", "-C", self.folder, *args)

    def read(self, path, remaining, *, missing_ok=False):
        entry = self.git("ls-tree", "-z", "-l", self.revision, "--", path)
        if not entry and missing_ok:
            return None
        info, sep, name = entry.partition(b"\t")
        _check(sep and name == path.encode() + b"\0", f"Missing file {path}")
        mode, kind, oid, size = info.split()
        _check(mode in (b"100644", b"100755") and kind == b"blob", f"Not a regular file {path}")
        _check(int(size) <= remaining, "Context budget exceeded. Narrow the scope.")
        data = self.git("cat-file", "blob", _id(oid.decode()))
        _check(len(data) == int(size), "Incomplete Git blob")
        return data


class _GitHub:
    def __init__(self, repo, ref, revision):
        self.repo, self.trees = repo, {}
        self.revision = revision or _id(self.get("ref/heads/" + quote(_path(ref)))["object"]["sha"])
        commit = self.get("commits/" + self.revision)
        _check(commit.get("sha", self.revision) == self.revision, "Unexpected GitHub commit")
        self.root = _id(commit["tree"]["sha"])

    def get(self, endpoint):
        return _api(self.repo, "git/" + endpoint)

    def read(self, path, remaining):
        oid = self.root
        parts = path.split("/")
        for i, part in enumerate(parts):
            if oid not in self.trees:
                tree = self.get("trees/" + oid)
                _check(not tree.get("truncated"), "Incomplete Git tree")
                self.trees[oid] = {e["path"]: e for e in tree["tree"]}
            entry = self.trees[oid].get(part)
            _check(entry, f"Missing file {path}")
            if i < len(parts) - 1:
                _check(entry["mode"] == "040000", f"Expected directory in {path}")
            else:
                _check(entry["mode"] in ("100644", "100755"), f"Not a regular file {path}")
                _check(
                    type(entry["size"]) is int and 0 <= entry["size"] <= remaining,
                    "Context budget exceeded. Narrow the scope.",
                )
            oid = _id(entry["sha"])
        blob = self.get("blobs/" + oid)
        _check(blob["encoding"] == "base64" and blob["sha"] == oid, "Unexpected GitHub response")
        data = base64.b64decode("".join(blob["content"].split()), validate=True)
        _check(len(data) == entry["size"], "Incomplete Git blob")
        return data


def _prepare(workspace, changed, use, task, revision, expected_map_sha256):
    config = Path(workspace).resolve(strict=True)
    raw = config.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    _check(
        expected_map_sha256 is None or digest == expected_map_sha256,
        "Workspace map changed. Check the new binding before reading.",
    )
    cfg = _parse(raw)
    areas = cfg["areas"]
    for seq in (changed, use):
        _check(
            hasattr(seq, "__iter__") and not isinstance(seq, (str, bytes, dict)),
            "Use lists of paths and areas",
        )
    use = tuple(use)
    _check(all(_label(key) and key in areas for key in use), "Unknown area")
    if task is not None:
        _check(_label(task) and task in cfg.get("tasks", {}), "Unknown or closed task")
    if revision is not None:
        _id(revision)
    return config, cfg, digest, set(use)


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


def preview(
    workspace, *, changed=(), use=(), task=None, revision=None, expected_map_sha256=None
):
    """Select from the map alone. A requested revision is syntax-checked, never resolved."""
    _, cfg, digest, explicit = _prepare(
        workspace, changed, use, task, revision, expected_map_sha256
    )
    return _select(cfg, digest, changed, explicit, task)


def load(
    workspace, *, changed=(), use=(), task=None, revision=None, pr=None, expected_map_sha256=None
):
    """Select documents by changed paths, areas or an explicitly permitted task.

    A PR number can substitute for the changed paths. A revision must name
    an exact commit. An empty selection fetches zero knowledge. A failed read
    raises an exception instead of returning a partial bundle.
    """
    config, cfg, digest, explicit = _prepare(
        workspace, changed, use, task, revision, expected_map_sha256
    )
    if pr is not None:
        _check(not changed, "Choose PR or changed paths")
        changed, metadata = _pr(cfg["project"], pr)
    result = _select(cfg, digest, changed, explicit, task)
    if pr is not None:
        result["pr"] = metadata
    if not result["documents"]:
        return result
    source = cfg["source"]
    if "github" in source:
        reader = _GitHub(source["github"], source["ref"], revision)
        result["source"] = source["github"]
    else:
        reader = _Git(config.parent / source["git"], source["ref"], revision)
        result["source"] = "local-git"
    result["revision"] = reader.revision
    remaining = MAX_BYTES
    for doc in result["documents"]:
        data = reader.read(doc["path"], remaining)
        _check(len(data) <= remaining and b"\0" not in data, "Oversized or binary document")
        remaining -= len(data)
        doc["text"] = data.decode("utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace")
    parser.add_argument("--changed", action="append", default=[])
    parser.add_argument("--use", action="append", default=[])
    parser.add_argument("--pr", type=int)
    parser.add_argument("--task")
    parser.add_argument("--revision")
    parser.add_argument("--expected-map-sha256")
    try:
        print(json.dumps(load(**vars(parser.parse_args())), indent=2))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(
            2,
            "Context unavailable. Report a guidance gap. "
            + (str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
            + "\n",
        )
