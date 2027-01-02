# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Install native workflows from a reviewed release. No settings or DB edits."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import subprocess


_UNSET = object()


def generation_offset(value):
    if value is _UNSET:
        return 0
    if type(value) is not int or not 1 <= value <= 999999:
        raise ValueError("workflowGeneration must be an integer from 1 to 999999")
    # Reserve the last three digits for the public workflow version.
    return value * 1000


def read_profile(path):
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("Duplicate profile key")
        return data

    profile = json.loads(path.read_text(), object_pairs_hook=unique)
    if not isinstance(profile, dict):
        raise ValueError("Expected a profile object")
    generation_offset(profile.get("workflowGeneration", _UNSET))
    return profile


def definition(projects, model=None, pulse=False, limit=2, view=None, *, generation=_UNSET):
    offset = generation_offset(generation)
    if not all(isinstance(p, str) and re.fullmatch(r"[A-Za-z0-9_:-]{1,150}", p) for p in projects.values()):
        raise ValueError("use T3 project IDs, never paths")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("invalid WIP limit")
    if view:
        path=Path(view)
        if not path.is_absolute() or path.resolve()!=path or path.name!="wd-portfolio-view.json" or not path.parent.is_dir():
            raise ValueError("Use a pre-existing private directory for the coordinator view")
        if path.parent.stat().st_mode & 0o077:
            raise ValueError("Projection directory must be owner-only")
    source = Path(__file__).with_name("wd-portfolio.ts").read_text(encoding="utf-8")
    for name in ("wd-portfolio", "wd-assignment", "wd-pulse"):
        header = re.escape(f'workflow("{name}",{{version:')
        source, count = re.subn(
            "^(" + header + r")([1-9][0-9]{0,2}),",
            lambda match: f"{match[1]}{offset + int(match[2])},", source, flags=re.MULTILINE)
        if count != 1:
            raise ValueError(f"Expected one {name} header with public version 1 through 999")
    return (source.replace("/*PRIVATE_VIEW*/null",json.dumps(view)).replace("/*REGISTERED_PROJECTS*/{}", json.dumps(projects, sort_keys=True))
            .replace("/*WIP_LIMIT*/2", str(limit))
            .replace("/*PULSE*/[]", '[every("6 hours")]' if pulse else '[]')
            .replace("/*WORKER_MODEL*/null", json.dumps(model)))


def verify_definition(profile, *, required=True):
    """Compare the trusted on-disk workflow with this release and its host settings."""
    root = Path(profile["home"])
    dest = Path(profile["workflows"])
    if dest != root / "workflows" or not dest.is_absolute() or dest.resolve() != dest:
        raise ValueError("use a trusted absolute workflow directory")
    path = dest / "wd-portfolio.ts"
    data = definition(profile["bindings"], profile.get("model"), profile.get("pulse") is True,
                      profile.get("limit", 2), profile.get("view"),
                      generation=profile.get("workflowGeneration", _UNSET))
    if path.is_symlink():
        raise ValueError("refuse workflow symlink")
    if path.exists():
        if not path.is_file() or path.read_bytes() != data.encode("utf-8"):
            raise ValueError("different installed definition, review the workflow and profile before proceeding")
    elif required:
        raise ValueError("missing workflow definition, verify deployment first")
    return path, data


def write_once(path, data):
    if path.resolve()!=path or path.is_symlink():
        raise ValueError("refuse symlink")
    if path.exists():
        if path.is_file() and path.read_bytes() == data.encode("utf-8"):
            return
        raise ValueError("different installed definition, review and version it before replacing")
    path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".wd-") as f:
        f.write(data)
        f.flush()
        os.link(f.name, path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("--check", action="store_true", help="Validate without installing a workflow")
    args = parser.parse_args()
    if args.profile.resolve()!=Path(os.path.abspath(args.profile)) or args.profile.stat().st_mode & 0o077:
        parser.error("Use an owner-only local profile at a canonical path")
    try:
        profile = read_profile(args.profile)
    except ValueError as error:
        parser.error(str(error))
    home = Path(profile["home"])
    if (not home.is_absolute() or home.resolve()!=home or not home.is_dir()
            or os.environ.get("T3CODE_HOME") and Path(os.environ["T3CODE_HOME"]).resolve()!=home):
        parser.error("Check the target T3 home")
    projects = profile["projects"]
    bindings = profile["bindings"]
    if (not isinstance(projects,dict) or not isinstance(bindings,dict)
            or profile["coordinator"] not in projects or set(projects)!=set(bindings)
            or len(set(bindings.values()))!=len(projects)
            or len({Path(v).resolve() for v in projects.values()})!=len(projects)
            or any(not Path(v).is_absolute() or not Path(v).is_dir() for v in projects.values())):
        parser.error("Use distinct local checkouts and corresponding registered project IDs")
    common = set()
    for path in projects.values():
        def root(mode):
            return Path(subprocess.check_output(["git","-C",path,"rev-parse","--path-format=absolute",mode],
                                                text=True,timeout=5).strip()).resolve(strict=True)
        if root("--show-toplevel") != Path(path):
            parser.error("Register canonical checkout roots")
        common.add(root("--git-common-dir"))
    if len(common) != len(projects):
        parser.error("Use one binding per Git repository")
    cli = Path(profile["cli"])
    if not cli.is_absolute() or not cli.is_file() or not os.access(cli,os.X_OK):
        parser.error("Set an approved absolute T3 executable")
    try:
        path, data = verify_definition(profile, required=False)
        if args.check:
            state = "Definition matches on disk." if path.exists() else "Workflow not installed."
            print("Profile format and local paths verified.", state, "Server not checked. Verify target identities separately.")
            sys.exit(0)
        write_once(path, data)
    except ValueError as error:
        parser.error(str(error))
    print("Verified definition on disk. Server not checked. Verify each changed workflow with a fresh run.")
