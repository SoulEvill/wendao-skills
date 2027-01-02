# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Offline portfolio snapshot. All supplied content is untrusted."""
from base64 import b64encode
from datetime import datetime
from hashlib import sha256
from html import escape
import re
if __package__:
    from . import panels
else:
    import panels
from urllib.parse import urlsplit


def _text(value):
    return escape(str(value))


def _link(url, label):
    # T3 may be self-hosted. Show the destination and reject ambiguous authorities.
    try:
        parts = urlsplit(url)
        if (parts.scheme == "https" and parts.hostname and parts.port != 0
                and re.fullmatch(r"(?:[A-Za-z0-9._-]+|\[[A-Fa-f0-9:.]+\])(?::[0-9]+)?", parts.netloc)
                and url.isprintable() and not re.search(r'[\s\\<>"]', url)):
            return (f'<a href="{_text(url)}" target="_blank" rel="noopener noreferrer">'
                    f'<bdi>{_text(label)}</bdi> · {_text(parts.netloc)} ↗</a>')
    except ValueError:
        pass
    return f'{_text(label)} · Link unavailable'


def _list(title, rows, empty):
    entries = "".join(f"<li>{row}</li>" for row in rows)
    return f"<h3>{title}</h3>" + (f"<ul>{entries}</ul>" if entries else f"<p>{empty}</p>")


def _thread(thread):
    flags = " · Settled" if thread["settled"] else ""
    if thread.get("snoozed") and not thread["settled"]:
        flags += " · Snoozed"
    if thread.get("pendingBackgroundTasks"):
        flags += " · Background tasks"
    if thread["waitingForInput"] and not thread["settled"]:
        flags += " · Waiting for input"
    return (f'{_link(thread["link"], "T3 · " + thread["id"])}<br>'
            f'{_text(thread["project"])} · {_text(thread["status"])}{flags}')


def _location(location):
    skill = f'<b>Skill</b> {_text(location["skill"])}' if location["skill"] else "No skill"
    return (f'<b>Scope</b> {_text(location["scope"])} · <b>Repository</b> {_text(location["repo"])}<br>'
            f'<b>Component</b> {_text(location["component"])} · {skill}<br>'
            f'<b>Path</b> <code>{_text(location["path"])}</code>')


_ROLES = {"prHead": "PR head", "reviewed": "Reviewed", "ci": "CI", "tested": "Tested",
          "reported": "Reported", "passed": "Passed", "squash": "Squash merge", "installed": "Installed"}
# Compare within one observation. A squash creates a new commit, outside the PR checks.
_COMPARE = {
    "reviewed": ("prHead",),
    "ci": ("prHead", "reviewed"),
    "tested": ("prHead", "reviewed", "ci"),
    "reported": ("prHead", "reviewed", "ci", "tested"),
    "passed": ("prHead", "reviewed", "ci", "tested", "reported"),
    "installed": ("squash",),
}
_BASELINES = {"prHead": "PR head", "reviewed": "reviewed revision", "ci": "CI revision",
              "tested": "tested revision", "reported": "reported revision", "squash": "squash merge"}


def _revisions(summary):
    """One complete observation per fact. Never join reports or extract pins from prose."""
    if not isinstance(summary, str) or not summary.startswith("WD-REV1 "):
        return {}
    fields = {}
    for pair in summary.split(" ")[1:]:
        key, _, value = pair.partition("=")
        if key in fields:
            return {}
        if key == "ciResult":
            if value not in ("pending", "passed", "failed", "cancelled", "skipped"):
                return {}
        elif key not in _ROLES or not re.fullmatch("[0-9a-f]{40}", value):
            return {}
        fields[key] = value
    return {} if "ciResult" in fields and "ci" not in fields else fields


def _revision_rows(fields):
    rows, mismatch = [], False
    for key, label in _ROLES.items():
        pin = fields.get(key)
        value = f"<code>{pin}</code>" if pin else "Unknown"
        if key == "ci" and pin:
            value += " · CI result " + fields.get("ciResult", "unknown")
        for baseline in _COMPARE.get(key, ()):
            if not pin or baseline not in fields:
                continue
            name = _BASELINES[baseline]
            if pin != fields[baseline]:
                mismatch = True
                value += f' · <b class="failed">{name} mismatch</b>'
            elif baseline in ("prHead", "squash"):
                value += f" · matches {name}"
        rows.append(f"<dt>{label}</dt><dd>{value}</dd>")
    return '<b>Reported revisions</b><dl>' + "".join(rows) + '</dl>', mismatch


def _evidence(item):
    rows = []
    structured = mismatch = False
    for fact in item["evidence"]:
        fields = _revisions(fact["summary"])
        if fields:
            structured = True
            body, differs = _revision_rows(fields)
            mismatch |= differs
        else:
            body = _text(fact["summary"])
        source = f'{_link(fact["link"], fact["id"])} · r{_text(fact["revision"])}'
        if fact["revision"] != item["revision"]:
            source += ' · <b class="failed">item revision mismatch</b>'
        if fact.get("at"):
            source += " · " + _text(fact["at"])
        rows.append(f"{body}<br>{source}")
    evidence = _list("Evidence", rows, "No evidence recorded")
    if not structured:
        evidence += '<p>Unknown revisions · ' + ", ".join(_ROLES.values()) + '. CI result unknown.</p>'
    hint = '<small class="failed">Revision mismatch in evidence</small>' if mismatch else ""
    return evidence, hint


def _item(item, waiting):
    fields = {key: _text(item[key]) for key in
              ("id", "initiative", "project", "owner", "outcome", "next", "state", "revision", "parent")}
    flags = (" · Held" if item["held"] else "") + (" · Input requested" if waiting else "")
    if item["held"] and item.get("reason"):
        flags+=" · "+_text(item["reason"])
    parent = f' · Parent {fields["parent"]}' if item["parent"] else ""
    category = f' · <b>Category</b> {_text(item["category"])}' if item.get("category") else ""
    locations = _list("Target locations", map(_location, item.get("locations", [])), "No locations recorded")
    tags = " ".join(f"<span>#{_text(tag)}</span>" for tag in item["tags"])
    threads = _list("T3 threads", map(_thread, item["threads"]), "No linked threads")
    evidence, hint = _evidence(item)
    refs = _list("References", (_link(url, url) for url in item["refs"]), "") if item["refs"] else ""
    return f"""<details id="{panels.anchor(item['id'])}" data-project="{fields['project']}" data-state="{fields['state']}">
<summary><span class="meta">{fields['project']} / {fields['id']}</span>
<span class="badge">{fields['state']}{flags}</span>
<strong>{fields['outcome'] or 'Outcome missing'}</strong>
{panels.target_hint(item)}{hint}
<span class="next"><b>{fields['owner'] or 'Unassigned'}</b> · {fields['next'] or 'Next action missing'}</span>
</summary><div class="body">{fields['initiative']} · r{fields['revision']}{parent}{category}
<div class="tags">{tags}</div>{locations}{threads}{evidence}{refs}</div></details>"""


def _health(project):
    if project.get("unavailable"):
        return f'<li>{_text(project["name"])} · unavailable</li>'
    p = {key: _text(project[key]) for key in ("name", "total", "settled", "active", "failed", "needsOwner")}
    failed = "failed" if project["failed"] else ""
    return f"""<li><b>{p['name']}</b><p>{p['settled']} of {p['total']} settled</p>
<div>{p['active']} active · <span class="{failed}">{p['failed']} failed</span> · {p['needsOwner']} need owner</div></li>"""


def _options(values):
    return "".join(f'<option value="{_text(v)}">{_text(v)}</option>' for v in values)


def _group(name, cards, empty):
    return f"""<section><h2>{name} <span class="count">{len(cards)}</span></h2>
{''.join(cards)}<p class="empty" {'hidden' if cards else ''}>{empty}</p></section>"""


def _view_time(snapshot):
    """Compare source clocks once. Opening the HTML cannot refresh either source."""
    label = "Management view · "
    stamp = snapshot.get("viewGeneratedAt")
    try:
        times = []
        for value in (snapshot["generatedAt"], stamp):
            if not isinstance(value, str) or not re.fullmatch(
                    r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)",
                    value, re.ASCII):
                return label + "Unknown"
            times.append(datetime.fromisoformat(value))
    except ValueError:
        return label + "Unknown"
    seconds = (times[0] - times[1]).total_seconds()
    minutes, remainder = divmod(abs(seconds), 60)
    relation = "same time as snapshot"
    if seconds:
        direction = "older" if seconds > 0 else "newer"
        relation = f"{int(minutes)}m {remainder:g}s {direction} than snapshot"
    return label + f'<time datetime="{_text(stamp)}">{_text(stamp)}</time> · {relation}'


def render(snapshot: dict) -> str:
    """Return a standalone report with a static fallback for script-free viewers."""
    items, projects, failures = snapshot["items"], snapshot["projects"], snapshot["failures"]
    decisions, rest = [], []
    for item in items:
        waiting = any(not t["settled"] and t["waitingForInput"] for t in item["threads"])
        group = decisions if item["state"] == "Decision" or waiting or item["held"] else rest
        group.append(_item(item, waiting))
    names = sorted({i["project"] for i in items}, key=str.casefold)
    states = ("Inbox", "Ready", "Active", "Review", "Decision", "Waiting", "Parked", "Done")
    gaps = _list("Coverage gaps", map(_text, failures), "No collection failures reported")
    health = "".join(map(_health, projects)) or "<li>No project health available</li>"
    coverage = f"{len(failures)} coverage gap{'s' if len(failures) != 1 else ''}" if failures else "Project health"
    alerts = _list("Unlinked threads needing attention", (_thread(t) for t in snapshot.get("unlinked", [])), "None")
    extra = "roadmap" in snapshot
    before = after = ""
    if extra:
        before = ('<nav aria-label="Views"><a href="#roadmap">Roadmap</a><a href="#repositories">Repositories</a>'
                  '<a href="#items">Work items</a><a href="#guide">Guide</a></nav>'
                  + panels.roadmap(snapshot) + panels.repositories(snapshot, _thread) + '<div class="panel" id="items">')
        after = '</div>' + panels.guide()
    stamp = _text(snapshot["generatedAt"])
    script = _SCRIPT + (panels.SCRIPT if extra else "")
    digest = b64encode(sha256(script.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>Portfolio snapshot</title><style>{_CSS}{panels.CSS}</style></head><body>
<header><div class="meta">Portfolio / Offline snapshot</div><h1>Portfolio</h1>
Host snapshot · <time datetime="{stamp}">{stamp}</time><span id="age"></span>
<a href="#health">{coverage} ↓</a><p>{_view_time(snapshot)}</p></header>
{before}<div id="filters" hidden><label>Search items<input type="search" placeholder="Outcome, owner, tag…" id="query"></label>
<label>Area<select id="project"><option value="">All areas</option>{_options(names)}</select></label>
<label>State<select id="state"><option value="">All states</option>{_options(states)}</select></label>
<button type="button">Reset</button><output aria-live="polite"></output></div>
<main><div class="items">{_group("Owner decisions", decisions, "No decisions in this view.")}
{_group("Other work", rest, "No other items in this view.")}</div>
<aside id="health"><h2>Project health</h2><div class="meta">All projects · Threads</div>
<div class="{'warning' if failures else 'coverage'}">{gaps}</div>
<ul class="health">{health}</ul>{alerts}</aside></main>{after}<script>{script}</script></body></html>"""


_SCRIPT = r"""
const find = s => document.querySelector(s);
const filters = find('#filters'), query = find('#query'), project = find('#project'), state = find('#state');
function update() {
  const term = query.value.trim().toLowerCase();
  let total = 0, shown = 0;
  for (const section of document.querySelectorAll('section')) {
    let count = 0;
    for (const card of section.querySelectorAll('details')) {
      card.hidden = !!((project.value && card.dataset.project !== project.value) ||
        (state.value && card.dataset.state !== state.value) ||
        (term && !card.textContent.toLowerCase().includes(term)));
      if (!card.hidden) count++;
      total++;
    }
    section.querySelector('.count').textContent = count;
    section.querySelector('.empty').hidden = count > 0;
    shown += count;
  }
  find('output').textContent = shown + ' of ' + total + ' items';
}
filters.oninput = update;
find('#filters button').onclick = () => { query.value = project.value = state.value = ''; update(); query.focus(); };
update();
filters.hidden = false;
const generated = find('time').dateTime;
const mins = Math.floor((Date.now() - Date.parse(generated)) / 60000);
if (Number.isFinite(mins) && /(?:Z|[+-]\d\d:?\d\d)$/i.test(generated)) {
  find('#age').textContent = mins < 0 ? ' · Future timestamp' : ' · ' +
    (mins < 60 ? mins + 'm' : mins < 1440 ? Math.floor(mins/60) + 'h' : Math.floor(mins/1440) + 'd') + ' ago at open';
}
"""

_CSS = """
*{box-sizing:border-box}body{margin:auto;max-width:1160px;padding:clamp(16px,4vw,48px);color:#193630;
background:#f4f6f2;font:16px/1.5 system-ui,sans-serif;overflow-wrap:anywhere}
header,.body,aside,.next,output{color:#496159;font-size:.91rem}h1,h2,h3,b,strong{color:#142f2a}
header a{display:inline-block;margin-left:8px;font-weight:600}
h1,h2,h3,p,ul{margin:0}h1{font-size:clamp(2.2rem,6vw,3.5rem);letter-spacing:-.05em;line-height:1.2}
.meta,label,h3{font-size:.76rem;letter-spacing:.08em;text-transform:uppercase;font-weight:700;color:#416158}
#filters:not([hidden]),main{display:grid;gap:14px;align-items:start;margin:26px 0}
#filters:not([hidden]){grid-template-columns:2fr 1fr 1fr auto auto;align-items:end}
input,select,button{display:block;background:white;border:1px solid #a5b6ad;border-radius:9px;padding:9px;
font:1rem system-ui;color:#153b32;min-height:44px;width:100%;margin-top:4px}
button,summary,select{cursor:pointer}button{background:#12594c;color:white;padding-inline:16px}
output{align-self:end;line-height:44px}main{grid-template-columns:2fr 1fr;gap:26px}
main>*,label,section{min-width:0}section{margin-bottom:28px}h2{font-size:1.24rem;letter-spacing:-.02em}
.count,.badge{display:inline-block;background:#e2eee8;color:#185348;border-radius:16px;padding:2px 10px;font-size:.83rem}
.count{vertical-align:middle}details,aside,.empty{border-radius:14px;border:1px solid #d7e0d9;background:white}
details,.empty{margin-top:10px}aside,.empty,summary,.body{padding:18px}
section:first-child details{border-left:4px solid #d08a22}
section:first-child .count,section:first-child .badge,.warning{background:#fff1d6;color:#754408}
summary{list-style:none;position:relative;padding-right:44px;border-radius:14px}
summary::-webkit-details-marker{display:none}summary:after{content:'+';position:absolute;right:16px;top:14px;font-size:1.3rem}
details[open] summary:after{content:'−'}summary:hover,button:hover{box-shadow:inset 0 0 0 2px #538d79}
:focus-visible{outline:3px solid #175dc6;outline-offset:3px}.badge{margin-left:6px}
strong{display:block;font-size:1.12rem;margin:6px 0}a{color:#006859;text-underline-offset:3px}
summary .target{display:block;color:#496159;margin-bottom:6px}summary .failed{display:block;font-weight:700}
.body code{white-space:pre-wrap}.body dl{gap:6px;margin:8px 0 0}.body dd{min-width:0}
.body,.health li{border-top:1px solid #dce6df}.tags span{margin-right:6px;color:#166454}
h3{margin-top:16px}ul{padding-left:20px}li+li{margin-top:8px}
.warning,.coverage{margin:16px 0;padding:12px;border-radius:9px}.coverage{background:#eef5ef}
aside h3{margin:0;color:inherit}.health{list-style:none;padding:0}.health li{padding:14px 0}
progress{width:100%;height:10px;accent-color:#177662}.failed{color:#943922}
@media(max-width:760px){
main{display:block}header a{display:block;margin:8px 0}
#filters:not([hidden]){grid-template-columns:1fr 1fr;gap:10px}label:first-child{grid-column:1/-1}
output{text-align:center}.badge{margin:4px 0 0}.meta{display:block}}
"""
