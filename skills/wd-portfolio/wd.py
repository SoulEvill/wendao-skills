# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Approved local T3 CLI adapter. Never fetch messages or execute record contents."""
import argparse
import collections
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

if __package__:
    from . import dashboard, observe, views, exchange, install
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import dashboard, observe, views, exchange, install

ROOT = "portfolio/v1/"
ITEM_ID = re.compile(r"[A-Z][A-Z0-9-]{0,30}-[1-9][0-9]{0,10}")
STATES = ("Decision","Active","Review","Waiting","Ready","Inbox","Parked","Done")


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def repo(path):
    return Path(subprocess.check_output(["git","-C",str(path),"rev-parse","--path-format=absolute","--git-common-dir"],
                                        timeout=5,stderr=subprocess.DEVNULL,text=True).strip()).resolve(strict=True)


def select_home(config):
    """Pin every child CLI to the approved local T3 home, including metadata reads."""
    home = Path(config["home"])
    if not home.is_absolute() or home.resolve(strict=True) != home or not home.is_dir():
        raise ValueError("Use an existing canonical T3 home")
    current = os.environ.get("T3CODE_HOME")
    if current and Path(current).resolve() != home:
        raise ValueError("Wrong T3 environment")
    # This command is a one-shot process. Remove inherited routing overrides
    # before running Git or T3. Keep the active thread for report validation.
    keep = {"T3CODE_THREAD_ID", "T3CODE_TELEMETRY_ENABLED", "T3CODE_TELEMETRY_TIER",
            "T3CODE_OTEL_SDK_DISABLED"}
    for key in list(os.environ):
        if (key.startswith("T3CODE_") and key not in keep) or key in {
            "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
            "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"
        }:
            del os.environ[key]
    os.environ["T3CODE_HOME"] = str(home)


def checkout(path):
    return Path(subprocess.check_output(["git","-C",str(path),"rev-parse","--show-toplevel"],
                                        timeout=5,stderr=subprocess.DEVNULL,text=True).strip()).resolve(strict=True)


def scope(config,action):
    here=repo(Path.cwd())
    matches=[]
    for k,v in config["projects"].items():
        try:
            if repo(v)==here:
                matches.append(k)
        except (OSError,subprocess.SubprocessError):
            continue
    if len(matches)!=1:
        raise ValueError("No unique project binding")
    selected=matches[0]
    if selected==config["coordinator"] and action!="report":
        current=checkout(Path.cwd())
        if current!=Path(config["projects"][selected]):
            if action not in ("view","roadmap") or str(current) not in config.get("readCheckouts",[]):
                raise ValueError("Use the bound coordinator checkout")
    return selected


def call(config,*args):
    cli=config["cli"]
    if not os.path.isabs(cli):
        raise ValueError("Absolute CLI path required")
    r=subprocess.run([cli,"workflow",*args,"--json"],capture_output=True,timeout=25,stdin=subprocess.DEVNULL)
    if r.returncode:
        raise ValueError("T3 workflow request failed. Check Workflows, permissions and server availability.")
    return json.loads(r.stdout)


def start(config,name,payload,attempt=''):
    if config.get("allowCliPayloads") is not True:
        raise ValueError("This CLI requires command-line payloads. Confirm host isolation with the owner first")
    install.verify_definition(config)
    source=json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    if len(source.encode())>90000:
        raise ValueError("Request too large for the CLI")
    key=hashlib.sha256((attempt+"\n"+source).encode()).hexdigest()
    run=call(config,"start",name,"--input",source,"--key",key)["run"]
    for _ in range(25):
        if run["status"]=="completed":
            answer=run["result"]
            if isinstance(answer,dict) and answer.get("ok") is False:
                raise ValueError(answer["message"])
            return dict(run=run["runId"],result=answer)
        if run["status"]=="waiting" and payload.get("command",{}).get("op")=="resume":
            return dict(run=run["runId"],pending="Owner must release the hold in Workflows > Needs you")
        if name=="wd-assignment" and run["status"] in ("running","waiting"):
            return dict(run=run["runId"],status=run["status"])
        if run["status"]!="running":
            break
        time.sleep(.16)
        run=call(config,"show",run["runId"])["run"]
    raise ValueError("Verify run before taking action: "+run["runId"]+" "+run["status"])


def records(config):
    data=call(config,"store","list",ROOT)
    rows={}
    facts=collections.defaultdict(list)
    for ent in data:
        k,v=ent["key"],ent["value"]
        if k.startswith(ROOT+"item/"):
            if k!=ROOT+"item/"+v["id"] or v["state"] not in STATES or v["id"] in rows:
                raise ValueError("Invalid item binding")
            rows[v["id"]]=v
        elif k.startswith(ROOT+"fact/"):
            if k!=ROOT+"fact/"+v["item"]+"/"+v["id"]:
                raise ValueError("Invalid evidence binding")
            facts[v["item"]].append(v)
        else:
            raise ValueError("Unknown record type")
    if set(facts)-set(rows):
        raise ValueError("Orphan evidence")
    return rows,facts


def assignment_threads(steps):
    """Keep usable links even if another step is malformed."""
    if not isinstance(steps,list):
        return [],False
    ids=[]
    complete=True
    for step in steps:
        if not isinstance(step,dict):
            complete=False
            continue
        thread=step.get("threadId")
        if thread is None:
            continue
        if not isinstance(thread,str) or not thread.strip():
            complete=False
            continue
        ids.append(thread)
    return ids,complete


def snapshot(config,spec=None):
    rows,facts=records(config)
    if not rows:
        raise ValueError("No board. Verify profile and initialization")
    projects,threads,gaps=observe.observe(config["cli"],config["projects"],bindings=config["bindings"])
    listed=dict(threads)
    # Outstanding reservations have no worker evidence until they return.
    in_flight=collections.defaultdict(list)
    # Closing an item or succeeding on a retry leaves earlier reservations
    # unresolved until evidence matches the original item, revision and run.
    recorded={(k,str(f["revision"]),f["id"]) for k,xs in facts.items() for f in xs}
    prefix="portfolio-receipt/v1/assignment/"
    for entry in call(config,"store","list",prefix):
        run=entry["key"][len(prefix):]
        key,revision=entry["value"].rsplit("@",1)
        if (key,revision,"assignment-"+run) in recorded or key not in rows:
            continue
        reconciled=(key,revision,"reconciled-"+run) in recorded
        attempt=run+"@"+revision
        try:
            info=call(config,"show",run)
        except (OSError,ValueError,subprocess.SubprocessError,KeyError,TypeError):
            info=None
        details=info.get("run") if isinstance(info,dict) else None
        status=details.get("status") if isinstance(details,dict) else None
        mismatch=isinstance(details,dict) and details.get("runId",run)!=run
        if mismatch or not isinstance(status,str) or not status.strip():
            # An exact coordinator report survives missing history. A conflicting
            # run identity still warrants a coverage warning.
            if mismatch or not reconciled:
                gaps.append(key+" · assignment unavailable · "+attempt)
            continue
        outcome=details.get("result")
        rejected=(status=="completed" and isinstance(outcome,dict) and outcome.get("ok") is False)
        if reconciled and (status in ("failed","cancelled") or rejected):
            continue
        if rows[key]["state"]=="Done" or status not in ("running","waiting"):
            reason="rejected" if rejected else status
            gaps.append(key+" · assignment without evidence · "+reason+" · "+attempt)
        links,complete=assignment_threads(info.get("steps"))
        in_flight[key].extend(links)
        if not complete:
            gaps.append(key+" · assignment steps unavailable · "+attempt)
    ids={e["thread"] for xs in facts.values() for e in xs}
    ids.update(t for ts in in_flight.values() for t in ts)
    ids.update(t for r in rows.values() for t in r["threads"])
    missing=sorted(t for t in ids if t.startswith("workflow:") and t not in threads)
    if len(missing)>32:
        gaps.append("Only 32 delegated threads checked. Inspect individual runs for more.")
    threads.update(observe.delegated(config["cli"],missing[:32],config["bindings"]))
    items=[]
    linked=set()
    for key,r in rows.items():
        evidence=sorted(facts[key],key=lambda e:e["at"],reverse=True)
        ids=list(dict.fromkeys(r["threads"]+in_flight[key]+[e["thread"] for e in evidence if e["thread"]]))
        linked.update(ids)
        if any(i not in threads for i in ids):
            gaps.append(key+" has unavailable thread links")
        items.append(dict(r,threads=[threads[i] for i in ids if i in threads],evidence=evidence))
    items.sort(key=lambda x:(STATES.index(x["state"]),x["id"]))
    exceptions=[t for i,t in threads.items() if i not in linked and not t["settled"] and
                (t["waitingForInput"] or t["status"] in ("failed","running","waiting","queued"))]
    v=dict(generatedAt=now(),items=items,projects=projects,failures=gaps,unlinked=exceptions)
    return views.enrich(v,spec or {},config["projects"],listed)


def summary(view):
    lines=["T3 portfolio · "+view["generatedAt"]]
    counts=collections.Counter(x["state"] for x in view["items"])
    lines.append(" · ".join(f"{s} {counts[s]}" for s in STATES))
    for p in view["projects"]:
        if p.get("unavailable"):
            lines.append(p["name"]+" · Unavailable")
            continue
        lines.append("{name} · {total} threads · {open} open · {snoozed} snoozed · {settled} settled · {active} busy · {failed} failed · {needsOwner} input".format(**p))
    lines.extend("GAP · "+g for g in view["failures"])
    for r in view["items"]:
        if not r["held"] and r["state"] in ("Done","Parked") and not any(not t["settled"] and t["waitingForInput"] for t in r["threads"]):
            continue
        lines.append("{id} r{revision} · {state} · {owner} · {outcome} → {next}".format(**r))
        lines.extend(views.target_lines(r))
        if r["held"]:
            lines.append("  HOLD · "+r["reason"])
        for t in r["threads"]:
            if t["settled"]:
                continue
            lines.append("  "+t["project"]+" · "+t["status"]+" "+t["link"])
        if r["evidence"]:
            e=r["evidence"][0]
            lines.append("  Latest evidence r{revision} · {summary}".format(**e))
    for t in view["unlinked"]:
        lines.append("Unlinked · "+t["project"]+" · "+t["status"]+" "+t["link"])
    return "\n".join(lines)


def valid_view_items(rows):
    if not isinstance(rows, list) or not rows:
        return False
    seen = set()
    for row in rows:
        key = row.get("id") if isinstance(row, dict) else None
        if not isinstance(key, str) or not ITEM_ID.fullmatch(key) or key in seen:
            return False
        seen.add(key)
    return True


def private_view(config):
    path=Path(config["view"])
    if path.resolve()!=path or path.stat().st_mode & 0o077:
        raise ValueError("Unsafe projection")
    data=json.loads(path.read_text())
    if data["version"]!=1 or not data["items"]:
        raise ValueError("Missing management projection")
    age=dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(data["generatedAt"].replace("Z","+00:00"))
    if age.total_seconds() > 7*3600 or age.total_seconds() < -60:
        raise ValueError("Stale snapshot. Refresh from the host")
    return data


def accept_receipt(config,key,line,attempt):
    rows,_=records(config)
    row=rows[key]
    cmd=exchange.update(row,line)
    if cmd:
        result=start(config,"wd-portfolio",{"command":cmd},attempt)
    else:
        result={"result":{"ok":True,"message":"already current"}}
    current=records(config)[0][key]
    expected={**row, **cmd["patch"], "revision":row["revision"]+1} if cmd else row
    if any(current[k]!=expected[k] for k in ("tags","state","held","revision","next") if k in expected):
        raise ValueError("Reconcile receipt with the current item")
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile",type=Path,default=Path.home()/".config/wd-portfolio.json")
    parser.add_argument("--attempt",default="",help="New stable request ID only after a confirmed rejection")
    parser.add_argument("action",choices=["roadmap","repos","status","snapshot","html","get","view","apply","assign","pulse","report","receipt"])
    parser.add_argument("id",nargs="?")
    parser.add_argument("--confirm-source",action="store_true",help="Only for receipts from the verified sender on an approved channel")
    args=parser.parse_args()
    if args.profile.resolve() != Path(os.path.abspath(args.profile)) or args.profile.stat().st_mode & 0o077:
        raise ValueError("Use a private profile file at a canonical path")
    config=install.read_profile(args.profile)
    select_home(config)
    project=scope(config,args.action)
    if args.action=="report":
        # Workers see no portfolio rows. Verify their current thread in their own registered project.
        cmd=json.load(sys.stdin)
        if str(cmd.get("event","")).startswith(("assignment-","reconciled-")):
            raise ValueError("Assignment and reconciliation event names are reserved")
        tid=os.environ.get("T3CODE_THREAD_ID","")
        if cmd.get("op")!="report" or not tid or cmd.get("thread",tid)!=tid:
            raise ValueError("Expected a report from an identified T3 thread")
        _,live,gaps=observe.observe(config["cli"],{project:config["projects"][project]},bindings=config["bindings"])
        if gaps or tid not in live:
            raise ValueError("Unverified reporting thread")
        if config.get("allowWorkerReports") is not True:
            raise ValueError("Return evidence to the coordinator")
        if not ITEM_ID.fullmatch(cmd["id"]):
            raise ValueError("Invalid assignment ID")
        target=ROOT+"item/"+cmd["id"]
        matches=[e["value"] for e in call(config,"store","list",target) if e["key"]==target]
        if len(matches)!=1 or matches[0]["id"]!=cmd["id"] or tid not in matches[0]["threads"]:
            raise ValueError("Thread has no explicit assignment")
        cmd["thread"]=tid
        result=start(config,"wd-portfolio",{"command":cmd},args.attempt)
    elif project!=config["coordinator"]:
        raise ValueError("Only the coordinator checkout reads or manages the portfolio")
    elif args.action=="receipt":
        if not args.id:
            raise ValueError("Choose a dedicated release item")
        if not args.confirm_source:
            raise ValueError("Verify the approved channel and sender first")
        result=accept_receipt(config,args.id,sys.stdin.read(160),args.attempt)
    elif args.action=="view":
        result=private_view(config)
        result["failures"]=views.annotate_from_profile(result["items"],args.profile)
    elif args.action=="roadmap":
        data=private_view(config)
        spec,data["failures"]=views.optional_layout(args.profile)
        views.apply_layout(data,spec)
        print(views.report(data))
        return
    elif args.action in ("snapshot","html","status","repos"):
        spec,gaps=views.optional_layout(args.profile)
        v=snapshot(config,spec)
        v["failures"].extend(gaps)
        if args.action=="repos":
            print(views.repositories(v))
            return
        if args.action=="html":
            # Only the timestamp crosses from the optional projection into the host report.
            try:
                path = Path(config["view"])
                if (path.name == "wd-portfolio-view.json" and path.resolve() == path and path.is_file()
                        and not (path.parent.stat().st_mode | path.stat().st_mode) & 0o077):
                    # Use the duplicate-rejecting JSON reader in a single read of the changing file.
                    projection = install.read_profile(path)
                    stamp = projection["generatedAt"]
                    age = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(stamp)
                    rows = projection["items"]
                    if (type(projection["version"]) is int and projection["version"] == 1
                            and -60 <= age.total_seconds() <= 7*3600 and valid_view_items(rows)):
                        v["viewGeneratedAt"] = stamp
            except (OSError, KeyError, ValueError, TypeError, AttributeError, RuntimeError, OverflowError):
                pass  # Missing or unusable projection. The dashboard shows Unknown.
            print(dashboard.render(v))
            return
        if args.action=="status":
            print(summary(v))
            return
        result=v
    elif args.action=="get":
        rows,facts=records(config)
        result=dict(rows[args.id],evidence=facts[args.id])
        warnings=views.annotate_from_profile([result],args.profile)
        if warnings:
            result["locationWarnings"]=warnings
    elif args.action=="pulse":
        result=start(config,"wd-pulse",{"scheduledAt":now()})
    elif args.action=="assign":
        p=json.load(sys.stdin)
        p["project"]=config["bindings"][p["project"]]
        result=start(config,"wd-assignment",p,args.attempt)
    else:
        cmd=json.load(sys.stdin)
        if cmd["op"]=="seed":
            raise ValueError("Use the trusted one-time migration")
        result=start(config,"wd-portfolio",{"command":cmd},args.attempt)
    print(json.dumps(result,ensure_ascii=False))


if __name__=="__main__":
    try:
        main()
    except (OSError,subprocess.SubprocessError,KeyError,ValueError,TypeError,AttributeError) as error:
        sys.exit("Portfolio unavailable: "+(str(error) if type(error) is ValueError else type(error).__name__))
