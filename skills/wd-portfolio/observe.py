# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Read only the configured projects' T3 thread lists. Returned text is untrusted."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
import os
import subprocess


_WORKERS = 4
_TIMEOUT = 10
_ACTIVE = {"preparing", "queued", "starting", "running"}
_STATUSES = _ACTIVE | {
    "idle", "waiting", "completed", "failed", "interrupted", "cancelled", "rolled_back"
}


def _list_threads(cli, path):
    """None distinguishes unavailable projects from successful empty lists."""
    if not isinstance(cli, (str, os.PathLike)) or not os.fspath(cli):
        return None, "missing CLI executable"
    if not isinstance(path, (str, os.PathLike)) or not os.path.isabs(path):
        return None, "missing or invalid project path"
    path = os.fspath(path)
    try:
        result = subprocess.run(
            [cli, "thread", "list", "--project", path, "--json"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=_TIMEOUT,
        )
        if result.returncode:
            return None, "thread list failed"
        data = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        return None, "thread list timed out"
    except OSError:
        return None, "thread list unavailable"
    except (ValueError, RecursionError):
        return None, "invalid thread list response"

    if isinstance(data, list):
        data = {"threads": data}
    if not isinstance(data, dict) or not isinstance(data.get("threads"), list):
        return None, "missing or invalid thread list"
    if data.get("projectPath", path) != path:
        return None, "unexpected project in thread list"
    rows = data["threads"]
    total = data.get("total", len(rows))
    incomplete = (
        type(total) is not int
        or total != len(rows)
        or data.get("nextCursor") is not None
        or data.get("hasMore")
        or data.get("partial")
        or data.get("error")
    )
    return data, "partial thread list" if incomplete else None


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _thread(row, name):
    status = row.get("status")
    group = row.get("group")
    if isinstance(group, dict):
        group = group.get("name")
        if not _text(group):
            return None
    parent = row.get("parentThreadId")
    count = row.get("openPullRequestCount")
    flags = {key: row.get(key, False) for key in ("snoozed", "pinned", "blockedOnThreadWait")}
    pending = row.get("pendingBackgroundTasks", 0)
    if isinstance(pending, list):
        pending = len(pending)
    elif isinstance(pending, float) and pending.is_integer():
        pending = int(pending)
    if (
        not _text(row.get("link"))
        or not isinstance(status, str) or status not in _STATUSES
        or not isinstance(row.get("settled"), bool)
        or not isinstance(row.get("waitingForInput"), bool)
        or not all(isinstance(value, bool) for value in flags.values())
        or type(pending) is not int or pending < 0
        or (group is not None and not isinstance(group, str))
        or (parent is not None and not isinstance(parent, str))
        or (count is not None and (type(count) is not int or count < 0))
        or row.get("movedTo") is not None
    ):
        return None
    return {
        "id": row["threadId"],
        "link": row["link"],
        "status": status,
        "settled": row["settled"],
        "waitingForInput": row["waitingForInput"],
        **flags,
        "pendingBackgroundTasks": pending,
        "project": name,
        "openPullRequestCount": count or 0,
        "group": group or "",
        "parentThreadId": parent or "",
    }


def observe(cli, projects, *, bindings=None):
    """Return summaries in configuration order, unambiguous threads, and gaps.

    Open means awake and unsettled, regardless of run status. This operational
    breakdown makes no claim about UI visibility or work item progress.
    Active, failed and needsOwner can overlap across all unsettled threads.
    needsOwner follows the explicit waitingForInput flag.
    When bindings are supplied, each row must carry its project's configured ID.
    For incomplete lists retain validated links, but mark counts unavailable.
    """
    summaries, threads, failures = [], {}, []
    seen = Counter()
    by_project = {}
    incomplete = set()
    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        results = pool.map(partial(_list_threads, cli), projects.values())
        for name, (data, gap) in zip(projects, results):
            if gap:
                failures.append(f"{name}: {gap}")
                incomplete.add(name)
            if data is None:
                continue
            if bindings is None:
                project_id = data.get("projectId")
                default_row_id = project_id
            else:
                project_id = bindings.get(name)
                default_row_id = None
                if not _text(project_id):
                    failures.append(f"{name}: missing or invalid project binding")
                    continue
                if data.get("projectId", project_id) != project_id:
                    failures.append(f"{name}: unexpected project in thread list")
                    continue
            by_project[name] = []
            path = os.fspath(projects[name])
            for index, row in enumerate(data["threads"], 1):
                if not isinstance(row, dict) or not _text(row.get("threadId")):
                    failures.append(f"{name}: missing or invalid threadId at row {index}")
                    continue
                if row.get("projectPath", path) != path or (
                    project_id is not None and row.get("projectId", default_row_id) != project_id
                ):
                    failures.append(f"{name}: unexpected project at row {index}")
                    continue
                seen[row["threadId"]] += 1
                thread = _thread(row, name)
                if thread is None:
                    failures.append(f"{name}: invalid or incomplete thread at row {index}")
                    continue
                by_project[name].append(thread)
            if len(by_project[name]) != len(data["threads"]):
                incomplete.add(name)

    # A later duplicate makes even the first occurrence unsafe to associate.
    for name, rows in by_project.items():
        summary = dict(name=name, total=0, settled=0, snoozed=0, open=0, active=0, failed=0, needsOwner=0)
        for thread in rows:
            key = thread["id"]
            if seen[key] > 1:
                failures.append(f"{name}: duplicate threadId")
                incomplete.add(name)
                continue
            threads[key] = thread
            summary["total"] += 1
            if thread["settled"]:
                summary["settled"] += 1
            else:
                summary["snoozed" if thread["snoozed"] else "open"] += 1
                summary["active"] += (
                    thread["status"] in _ACTIVE or thread["pendingBackgroundTasks"] > 0
                )
                summary["failed"] += thread["status"] == "failed"
                summary["needsOwner"] += thread["waitingForInput"]
        if name in incomplete:
            summary["unavailable"] = True
        summaries.append(summary)
    return summaries, threads, failures


def delegated(cli, ids, bindings):
    """Workflow-owned threads do not appear in project lists. Fetch only pinned IDs."""
    labels={pid:name for name,pid in bindings.items()}
    def fetch(tid):
        try:
            p=subprocess.run([cli,"thread","show",tid,"--messages","0","--json"],
               stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
               timeout=_TIMEOUT,check=True)
            row=json.loads(p.stdout)["thread"]
            if row["threadId"]==tid and row["projectId"] in labels:
                if type(row.get("pendingRequestCount")) is int:
                    row.setdefault("waitingForInput",row["pendingRequestCount"]>0)
                return _thread(row,labels[row["projectId"]])
        except (subprocess.SubprocessError,OSError,ValueError,TypeError,KeyError):
            pass
        return None
    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        return {row["id"]:row for row in pool.map(fetch,ids) if row}
