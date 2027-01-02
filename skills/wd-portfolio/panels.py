# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""HTML fragments for navigable, offline portfolio views."""
from html import escape
import re
if __package__:
    from .views import DEFINITIONS
else:
    from views import DEFINITIONS


def esc(x):
    return escape(str(x))


def anchor(key):
    return "item-"+str(key).encode().hex()


def target_hint(item):
    locations = item.get("locations", [])
    if not locations:
        return '<small class="target">No locations recorded</small>'
    first = locations[0]
    name = first["skill"] or first["component"]
    label = f'{esc(first["scope"])} · {esc(first["repo"])} · {esc(name)}'
    more = f" +{len(locations) - 1} more" if len(locations) > 1 else ""
    return f'<small class="target"><b>Target</b> {label}{more}</small>'


def task(r, label="", source=""):
    state="Held" if r["held"] else r["state"]
    title=re.sub(r"\[([^\]]+)\]\(https://[^)]+\)",r"\1",r["outcome"])
    return f"""<a class="card" href="#{anchor(r['id'])}">
<span class="row"><span class="number">{esc(r['id'])} · {esc(source or r["project"])}</span>
<span class="badge" data-tone="{esc(state)}">{esc(state)}</span></span>
<strong>{esc(title)}</strong>{target_hint(r)}{label}<span class="route">See task ↗</span></a>"""


def roadmap(data):
    rows={r["id"]:r for r in data["items"]}
    links=[]
    sections=[]
    for i,track in enumerate(data.get("roadmap",[])):
        links.append(f'<a href="#track{i}">{esc(track["name"])}</a>')
        phases=[]
        seq=0
        for phase in track["phases"]:
            seq+=1
            lbl="Reference" if phase["reference"] else "Proposal" if phase["proposed"] else f"Phase {seq}"
            cards=[]
            for t in phase["tasks"]:
                r=rows[t["id"]]
                cues=[]
                if t["parent"]:
                    cues.append("Parent "+t["parent"])
                if t["blockers"]:
                    cues.append("Depends on "+", ".join(t["blockers"]))
                elif t["after"]:
                    cues.append("Dependencies met")
                if r["held"]:
                    cues.append(r.get("reason",""))
                if r["state"] not in ("Done","Parked"):
                    cues.append(r["next"])
                cards.append(task(r,"".join(f"<small>{esc(x)}</small>" for x in cues)))
            note=f'<p class="note">{esc(phase["note"])}</p>' if phase["note"] else ""
            phases.append(f'<div class="phase"><span class="number">{lbl}</span><h3>{esc(phase["name"])}</h3>{note}{"".join(cards)}</div>')
        sections.append(f'<article id="track{i}" class="track"><h2>{esc(track["name"])}</h2><p>{esc(track["goal"])}</p><div class="phases">{"".join(phases)}</div></article>')
    return f"""<div class="panel" id="roadmap"><h2>Roadmap by project</h2>
<p class="explain">Read each track in order. Separate tracks can progress in parallel. Only named dependencies block a step. Proposals are uncommitted.</p>
<div class="chips">{"".join(links)}</div>{"".join(sections)}</div>"""


def repositories(data,thread_html):
    rows={r["id"]:r for r in data["items"]}
    parts=[]
    for i,p in enumerate(data["projects"]):
        local="Local checkout · "+esc(p.get("branch","Unknown branch"))+" · "+esc(p.get("head","Unknown revision"))
        cards="".join(task(rows[k],source=source) for k,source in p.get("outcomes",{}).items())
        stats="Metadata unavailable"
        if not p.get("unavailable"):
            counts=[(p.get("open",p["total"]-p["settled"]),"open"), (p.get("snoozed",0),"snoozed"),
                    (p["settled"],"settled"),(p["active"],"busy"),(p["failed"],"failed"),(p["needsOwner"],"input")]
            stats="".join(f'<div><b>{esc(n)}</b> {label}</div>' for n,label in counts)
        lines=[]
        project_threads=[t for t in data.get("threadIndex",[]) if t["project"]==p["name"]]
        def order(t):
            return (t["settled"],not t["waitingForInput"],t["status"]!="failed",t["id"])
        for t in sorted(project_threads,key=order):
            label=t.get("group") or ("Pinned" if t.get("pinned") else "Thread")
            lines.append(f'<li data-settled="{int(t["settled"])}"><b>{esc(label)}</b> · {thread_html(t)}</li>')
        section=f'<button class="showthreads" aria-controls="threads{i}" aria-expanded="false">Browse threads ({len(lines)})</button><ul class="log" id="threads{i}">{"".join(lines)}</ul>' if lines else ""
        parts.append(f"""<article class="track"><h2>{esc(p["name"])}</h2><code>{local}</code>
<div class="numbers">{stats}</div><div class="tiles">{cards}</div>{section}</article>""")
    return f"""<div class="panel" id="repositories"><h2>Repositories</h2>
<p class="explain">Local branches and T3 project listings at export. Open, snoozed and settled partition the list. Busy, failed and input can overlap. Workflow-only threads appear in their linked tasks. No remote CI or merge status is inferred.</p>
<label class="switch"><input type="checkbox" id="settled"> Include settled threads in repository lists</label>
{"".join(parts)}</div>"""


def guide():
    terms=dict(DEFINITIONS)
    terms.update({"Open thread":"Unsettled and awake. The last run may already be finished.",
                  "Snoozed":"Temporarily hidden. Work can continue.",
                  "Settled":"Leaves the active list. Its history and linked tasks remain. Reopen or send a message to return.",
                  "Completed run":"One agent turn ended successfully. The outcome can still need a decision.",
                  "Failed run":"The last attempt failed. A repeated failure can have one common cause."})
    rows="".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k,v in terms.items())
    return f"""<div class="panel" id="guide"><h2>How to read this dashboard</h2>
<p class="explain">Use the roadmap to plan, repositories to inspect activity, and work items to see commitments. Native T3 settlement can end PR watching. Review active watches before settling.</p>
<p class="explain">Work areas group related tasks. Targets show where changes are intended. Evidence records what happened. A local checkout alone cannot confirm remote publication.</p>
<p class="explain">Each revision comparison uses one evidence report. Check the report time and item revision. Matching commits alone cannot establish a pass. Compare the installed revision with the squash merge, which can differ from the reviewed PR head.</p>
<article class="track"><h2>Update timing</h2><p>This export stays fixed. Ask the coordinator to refresh for a new view. The T3 coordinator reads a dated management summary after workflow changes and on each configured pulse. Host reports query T3 metadata on demand.</p></article>
<article class="track"><dl>{rows}</dl></article></div>"""


SCRIPT = """
const panels = Array.from(document.querySelectorAll('.panel'));
const nav = document.querySelectorAll('nav a');
const filter = document.querySelector('#filters');
const historySwitch = document.querySelector('#settled');
function showHistory() {
  for (const row of document.querySelectorAll('[data-settled="1"]')) row.hidden = !historySwitch.checked;
}
historySwitch.onchange = showHistory;
showHistory();
for (const btn of document.querySelectorAll('.showthreads')) {
  const list = document.getElementById(btn.getAttribute('aria-controls'));
  list.hidden = true;
  btn.onclick = () => {
    list.hidden = !list.hidden;
    btn.setAttribute('aria-expanded', String(!list.hidden));
    btn.textContent = list.hidden ? 'Browse threads ('+list.children.length+')' : 'Hide threads';
  };
}
function route(){
 const target = document.getElementById(location.hash.slice(1));
 const page = target?.closest('.panel') || panels[0];
 panels.forEach(p => { p.hidden = p !== page; });
 nav.forEach(a => a.setAttribute('aria-current', a.hash === '#'+page.id ? 'page' : 'false'));
 if(target && target.matches('details')) {
   query.value=project.value=state.value='';update();
   target.open = true;
   target.querySelector('summary').focus({preventScroll:true});
 }
 if(target && target !== page) target.scrollIntoView({block:'start'});
 else window.scrollTo(0,0);
}
window.addEventListener('hashchange',route);
route();
"""
CSS = """
[hidden]{display:none!important} html{scroll-padding-top:74px}
header{margin-bottom:18px}nav,.chips,.row,.switch{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
nav{position:sticky;top:0;padding:9px 0;background:#f4f6f2;z-index:2;border-bottom:1px solid #cedad4;margin-bottom:24px}
nav a,.chips a{padding:9px 14px;border-radius:10px;color:#28493f;text-decoration:none;font-size:.94rem;font-weight:600}
nav a[aria-current=page]{background:#114d44;color:#fff}.chips a{background:#e0ebe4;font-size:.82rem}
nav a:hover,.chips a:hover{box-shadow:inset 0 0 0 2px #91b5a8}
.explain,.track p,.note{font-size:.93rem;margin:.4rem 0 1rem;color:#486054;max-width:83ch}
.track{border:1px solid #cedad4;background:#fff;padding:22px;border-radius:18px;margin:20px 0}
.phases,.tiles,.numbers{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,255px),1fr));gap:16px}
.phase{border-top:3px solid #93b8aa;padding-top:10px;min-width:0}.phase h3{font-size:1rem;letter-spacing:0;text-transform:none;margin:4px 0 14px}
.number,.route{font-size:.74rem;font-weight:650;letter-spacing:.035em;color:#40685a}
.row{justify-content:space-between}.card{display:block;text-decoration:none;color:#1d4138;padding:13px 15px;background:#f4f7f5;border:1px solid #dae4de;border-radius:11px;margin-bottom:10px}
.card:hover{border-color:#428579;background:#edf7f1}.card strong{font-size:.99rem}.card small{display:block;line-height:1.5;color:#496159;margin-bottom:.6rem}
.badge[data-tone=Decision],.badge[data-tone=Held]{background:#ffe9bc;color:#713d00}
.badge[data-tone=Parked],.badge[data-tone=Waiting]{background:#e0e4ef;color:#414966}
.badge[data-tone=Done]{background:#e0e6e3;color:#4e5d56}
.numbers{grid-template-columns:repeat(6,1fr);margin:18px 0;color:#506a62;font-size:.87rem}
.numbers b{display:block;font-size:1.3rem}.track code{font-size:.86rem}
.switch{letter-spacing:0;text-transform:none;font-weight:500;font-size:.95rem}.switch input{margin:0;width:19px;min-height:20px;accent-color:#17564a}
.showthreads{width:auto;font-size:.9rem}.log{font-size:.93rem;margin-top:18px}.log li{overflow-wrap:anywhere}
dl{display:grid;grid-template-columns:1fr 3fr;gap:16px}dt{font-weight:700}dd{margin:0}
@media(max-width:700px){.track{padding:16px}.numbers{grid-template-columns:repeat(3,1fr)}nav{gap:3px}nav a{padding:8px 6px;font-size:.81rem}
.chips{gap:6px}.phases{display:block}.phase{margin-top:22px}.chips a{padding:7px 9px}html{scroll-padding-top:100px}dl{display:block}dd{margin:4px 0 18px}}
"""
