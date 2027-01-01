"""Read-only projections. Layout describes ordering and links only. T3 owns all status."""
import json
from pathlib import Path
import subprocess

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
    if value.get("version") != 1:
        raise ValueError("Unsupported roadmap layout version")
    return value


def plan(items, spec):
    rows = {x["id"]: x for x in items}
    tracks, seen, gaps = [], set(), []
    after = spec.get("after", {})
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

    for track in spec.get("tracks", []):
        phases = []
        for phase in track["phases"]:
            cards = []
            for key in phase["items"]:
                if key in seen:
                    raise ValueError("Duplicate placement in roadmap")
                seen.add(key)
                if key in rows:
                    cards.append(card(key))
                else:
                    gaps.append("Missing roadmap item "+key)
            phases.append(dict(name=phase["name"],note=phase.get("note",""),tasks=cards,
                               proposed=not phase["items"],reference=phase.get("reference",False)))
        tracks.append(dict(name=track["name"],goal=track["goal"],phases=phases))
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


def enrich(view, spec, projects, listed):
    view["roadmap"], gaps = plan(view["items"],spec)
    view["failures"].extend(gaps)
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
        related = spec.get("related",{}).get(name,[])
        ids = {}
        for row in view["items"]:
            if row["project"]==name:
                ids[row["id"]]="Primary"
            elif any(t["project"]==name for t in row["threads"]):
                ids[row["id"]]="Linked thread"
            elif row["id"] in related:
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
            if ph["note"]:
                out.append("  "+ph["note"])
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
    return "\n".join(lines+["GAP · "+x for x in view["failures"]])
