# Check one ticket before planning work

Use [ready.py](ready.py) with uv and Python 3.11+ from the wd-portfolio
directory. Supply a private, full `wd.py snapshot` on stdin as a single UTF-8
JSON object up to 8 MiB. A management view lacks the necessary coverage.

Confirm the current global WIP limit (1 to 100) and the complete list of
blocked owners with the coordinator. Repeat `--blocked-owner` for each exact
owner name. Omit it only for a confirmed empty list. Use `--coverage complete`
only after independently checking that the roadmap, board, project lists,
owner availability and assignment inventory are current and complete for this
decision. Include queued, paused and manual attempts. Reconcile any competing
work first. Snapshot silence cannot establish these facts.

For example, assume D-1 is Ready, owned by Editor and depends on an unheld
Done ticket. With one Active ticket and a limit of two, projected WIP is 2/2.

```sh
uv run --offline --no-project python -IB ready.py --help
uv run --offline --no-project python -IB ready.py --id D-1 --limit 2 \
  --coverage complete < snapshot.json
```

With the same snapshot, both examples below refuse the plan.

```sh
uv run --offline --no-project python -IB ready.py --id D-1 --limit 2 \
  --coverage complete --blocked-owner Editor < snapshot.json
uv run --offline --no-project python -IB ready.py --id D-1 --limit 2 \
  --coverage unknown < snapshot.json
```

- The selected ticket must be unheld and Ready, Active or Review. A blocked
  owner or linked thread awaiting owner input stops the check.
- Each task's `after` list in the roadmap tracks and phases names prerequisites.
  Follow every chain and require Done without a hold. Parent links have a
  separate rule. All ancestors of the selected ticket must be open and unheld.
  Missing links, cycles and inconsistent roadmap cards stop the check.
- Count Active and Review tickets across the board, including held tickets.
  Only a Ready ticket adds a slot to projected WIP.
- Missing or unknown coverage, incomplete project lists and snapshot failures
  stop the check. An exact `target location unrecorded` warning for a known ID
  remains advisory. It says nothing about assignments.

Exit 2 explains the first refusal. Resolve it and check fresh evidence.
Exit 0 reports a dated planning result only. The helper cannot authenticate
inputs, detect every omission or prevent races. It never changes state,
reserves work or dispatches an agent. Recheck ownership, revision, holds,
capacity and authorization on the host before any separate reservation.
