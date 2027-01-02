"""Ship the reader's offline contract with an independent workspace install."""
import argparse
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "skills"
SOURCE = ROOT / "wd-context/scripts"
DEST = ROOT / "wd-workspace/scripts/workspace_v1.py"


def extract(filename, names):
    raw = (SOURCE / filename).read_text(encoding="utf8")
    lines = raw.splitlines()
    parts = {}
    for node in ast.parse(raw).body:
        if isinstance(node, ast.FunctionDef):
            name = node.name
        elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        else:
            continue
        if name in names:
            parts[name] = "\n".join(lines[node.lineno - 1:node.end_lineno])
    return "\n\n\n".join(parts[name] for name in names)


def render():
    header = '''# /// script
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
'''
    pure = extract("context.py", (
        "VERSION", "MAX_DOCUMENTS", "MAX_BYTES", "_check", "_path", "_id",
        "_repo_name", "_label", "_unique", "_document", "_parse", "inspect_map",
        "_select",
    ))
    binding = extract("brief.py", ["_outside_git", "_check_pin_parent", "_map_pin", "_binding"])
    binding = binding.replace("context.inspect_map(", "inspect_map(")
    return header + "\n\n" + pure + "\n\n\n" + binding + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Reject contract drift")
    opts = parser.parse_args()
    expected = render()
    if opts.check:
        if not DEST.exists() or DEST.read_text(encoding="utf8") != expected:
            raise SystemExit("Rebuild with python scripts/build_workspace_contract.py")
    else:
        DEST.parent.mkdir(parents=True, exist_ok=True)
        DEST.write_text(expected, encoding="utf8")
