# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Read-only projections. Layout describes ordering and links only. T3 owns all status."""
import json
from pathlib import Path
import subprocess
import unicodedata

ROADMAP_GAP = "Roadmap metadata unavailable for planning. Check the private wd-roadmap.json."

DEFINITIONS = {
 "Inbox": "Captured idea. Scope and priority are undecided.",
 "Ready": "Scoped and available to start when authorized capacity is free.",
 "Active": "A person or agent owns the delivery. There may be no running agent.",
 "Review": "Implementation is awaiting verification or review.",
 "Decision": "A specific choice is needed from the owner.",
 "Waiting": "A dependency, permission or external result is missing.",
 "Parked": "Intentionally deferred until its revisit condition changes.",
 "Done": "Outcome accepted or resolved. It may be a decision or investigation without a PR.",
 "Hold": "Owner override. Blocks new reservations until explicitly released. Check in-flight work separately."
}


def layout(profile):
    path = Path(profile).parent / "wd-roadmap.json"
    if path.is_symlink():
        raise ValueError("Refusing redirected roadmap layout")
    if not path.exists():
        return {}
    value = json.loads(path.read_text())
    if not isinstance(value, dict) or value.get("version") != 1:
        raise ValueError("Unsupported roadmap layout version")
    return value


def optional_layout(profile):
    try:
        return layout(profile), []
    except (ValueError, OSError, RuntimeError):
        return {}, [ROADMAP_GAP]


def annotate(items, spec):
    """Join display-only targets by exact work ID, never by thread, title or checkout."""
    locations, categories = spec.get("locations", {}), spec.get("categories", {})
    if not isinstance(locations, dict) or not isinstance(categories, dict):
        return ["Invalid location or category map. Targets unavailable."]
    fields = {"scope", "repo", "component", "skill", "path"}
    def label(value):
        return isinstance(value, str) and value.isprintable() and 0 < len(value) <= 300 and value.strip() == value
    gaps = []
    for item in items:
        key = item["id"]
        category = categories.get(key.rpartition("-")[0], "")
        targets = locations.get(key, [])
        if category != "" and not label(category):
            gaps.append(key+" · invalid category")
            category = ""
        if not isinstance(targets, list) or any(
            not isinstance(t, dict) or set(t) != fields or
            any(not label(t[k]) for k in fields if k != "skill" or t[k] != "")
            for t in targets
        ):
            gaps.append(key+" · invalid target location")
            targets = []
        elif not targets and "locations" in spec:
            gaps.append(key+" · target location unrecorded")
        if category:
            item["category"] = category
        if "locations" in spec:
            item["locations"] = targets
    return gaps


def annotate_from_profile(items, profile):
    # The optional map must not suppress a successful readback or the private view.
    spec, gaps = optional_layout(profile)
    if gaps:
        return ["Location map unavailable. Check the private roadmap layout."]
    return annotate(items, spec)


def target_lines(item):
    if item.get("category"):
        yield "    Category · "+item["category"]
    if "locations" in item and not item["locations"]:
        yield "    Target · Unrecorded"
    for target in item.get("locations", []):
        skill = target["skill"] or "No skill"
        yield "    Target · {scope} · {repo} · {component} · ".format(**target)+skill+" · "+target["path"]


def _identifier(value):
    if not isinstance(value, str) or not value.isprintable():
        raise ValueError("Invalid roadmap identifier")
    return value


def _text(value, *, multiline=False):
    if not isinstance(value, str):
        raise ValueError("Expected roadmap text")
    # Joiners are used in scripts and emoji. Only notes may span lines.
    allowed = "\u200c\u200d"
    if multiline:
        value = value.replace("\r\n", "\n")
        allowed += "\n"
    if any(c not in allowed and unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in value):
        raise ValueError("Invalid roadmap text")
    return value


def _list(value):
    if not isinstance(value, list):
        raise ValueError("Expected a roadmap list")
    return value


def _id_map(mapping):
    for name, ids in mapping.items():
        _identifier(name)
        for key in _list(ids):
            _identifier(key)
    return mapping


def plan(items, spec):
    rows = {x["id"]: x for x in items}
    tracks, seen, gaps = [], set(), []
    after = _id_map(spec.get("after", {}))
    finished = set()
    def check(key, chain):
        if key in chain:
            raise ValueError("Cyclic roadmap prerequisite")
        if key in finished:
            return
        for dependency in after.get(key, []):
            check(dependency, chain | {key})
        finished.add(key)
    for key in after:
        check(key, set())

    def card(key):
        row = rows[key]
        missing = [d for d in after.get(key, []) if d not in rows]
        if missing:
            gaps.append(key+" has unknown prerequisites")
        blockers = [d for d in after.get(key, []) if d not in rows or rows[d]["held"] or rows[d]["state"]!="Done"]
        return dict(id=key, after=after.get(key, []), blockers=blockers, parent=row.get("parent",""))

    for track in _list(spec.get("tracks", [])):
        phases = []
        for phase in _list(track["phases"]):
            cards = []
            for key in _list(phase["items"]):
                _identifier(key)
                if key in seen:
                    raise ValueError("Duplicate placement in roadmap")
                seen.add(key)
                if key in rows:
                    cards.append(card(key))
                else:
                    gaps.append("Missing roadmap item "+key)
            reference = phase.get("reference", False)
            if not isinstance(reference, bool):
                raise ValueError("Invalid roadmap reference flag")
            phases.append(dict(name=_text(phase["name"]), note=_text(phase.get("note",""), multiline=True),
                               tasks=cards, proposed=not phase["items"], reference=reference))
        tracks.append(dict(name=_text(track["name"]),goal=_text(track["goal"]),phases=phases))
    extra = sorted(rows.keys()-seen)
    if extra:
        tracks.append(dict(name="Unplaced",goal="New or unmapped outcomes stay visible.",
                           phases=[dict(name="Needs placement",note="",proposed=False,reference=True,
                                        tasks=[card(key) for key in extra])]))
    return tracks,gaps


def checkout(path):
    # Two refs from explicitly registered local checkouts. No network, diffs or content.
    def git(*args):
        return subprocess.check_output(["git","-C",path,*args],timeout=4,
                                       stderr=subprocess.DEVNULL,text=True).strip()
    return dict(branch=git("rev-parse","--abbrev-ref","HEAD"),head=git("rev-parse","--short=9","HEAD"))


def apply_layout(view, spec):
    """Keep exact item annotations independent of planning errors."""
    try:
        section = "related"
        related = _id_map(spec.get("related", {}))
        section = "tracks or after"
        view["roadmap"], gaps = plan(view["items"],spec)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        related = {}
        view["roadmap"], gaps = plan(view["items"], {})
        gaps.append(f"{ROADMAP_GAP} Invalid {section} data.")
    view["failures"].extend(gaps)
    view["failures"].extend(annotate(view["items"], spec))
    return related


def enrich(view, spec, projects, listed):
    related = apply_layout(view, spec)
    view["threadIndex"] = list(listed.values())
    summaries = {p["name"]:p for p in view["projects"]}
    for name,path in projects.items():
        p = summaries.get(name)
        if p is None:
            p = dict(name=name,unavailable=True)
            view["projects"].append(p)
        try:
            p.update(checkout(path))
        except (OSError, subprocess.SubprocessError):
            view["failures"].append(name+" · local revision unavailable")
        ids = {}
        for row in view["items"]:
            if row["project"]==name:
                ids[row["id"]]="Primary"
            elif any(t["project"]==name for t in row["threads"]):
                ids[row["id"]]="Linked thread"
            elif row["id"] in related.get(name, []):
                ids[row["id"]]="Related"
        p["outcomes"]=ids
    return view


def report(view):
    rows={i["id"]:i for i in view["items"]}
    out=["Roadmap · "+view["generatedAt"]]
    for tr in view["roadmap"]:
        out.append("\n"+tr["name"]+" · "+tr["goal"])
        for i,ph in enumerate(tr["phases"],1):
            label="Reference" if ph["reference"] else "Proposed" if ph["proposed"] else str(i)
            out.append(label+" · "+ph["name"])
            for task in ph["tasks"]:
                r=rows[task["id"]]
                gate=" · requires "+", ".join(task["blockers"]) if task["blockers"] else ""
                out.append("  {id} · {state} · {outcome} · {next}".format(**r)+(" · HELD" if r["held"] else "")+gate)
                out.extend(target_lines(r))
            if ph["note"]:
                out.extend("  │ "+line for line in ph["note"].split("\n"))
    out.extend("GAP · "+g for g in view.get("failures",[]))
    return "\n".join(out)


def repositories(view):
    items = {i["id"]:i for i in view["items"]}
    lines = ["Repository activity · "+view["generatedAt"]]
    for repo in view["projects"]:
        lines.append("\n"+repo["name"]+" · "+repo.get("branch","unknown")+" @ "+repo.get("head","unknown"))
        if repo.get("unavailable"):
            lines.append("Thread metadata unavailable")
        else:
            lines.append("{open} open · {snoozed} snoozed · {settled} settled · {active} busy · {failed} failed · {needsOwner} input".format(**repo))
        for key, source in repo["outcomes"].items():
            item = items[key]
            state = "Held" if item["held"] else item["state"]
            reason = " · " + item["reason"] if item["held"] and item.get("reason") else ""
            lines.append(f'  {key} · {state} · {item["outcome"]} ({source}){reason}')
            lines.extend(target_lines(item))
    return "\n".join(lines+["GAP · "+x for x in view["failures"]])
