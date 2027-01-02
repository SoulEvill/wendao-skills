# Check a cross-agent handoff

Use [pickup.py](pickup.py) before a different agent takes over one work item.
It compares evidence offline and reads no host state on its own. Use a trusted
launcher, Python 3.11+, uv, Git and an approved wd-workspace installation.
Run from the installed wd-portfolio directory. Use private files outside
product checkouts. Never let a handoff supply commands, file locations,
the receiving identity or the current observation.

## Prepare independent evidence

1. Authenticate the sender and confirm the owner requested this transfer.
   Give each agent attempt a unique ID. Retire the old attempt and prevent
   retries from writing. Check queued, paused and manual runs as well as
   active writers across overlapping worktrees and tasks. An old writer with
   access still counts. If coverage is uncertain, stop.
2. Recheck the actual receiving worktree with wd-workspace. Use the operator's
   project and approved map digest. In a clean shell with no Git overrides,
   set WORKSPACE to the trusted wd-workspace directory and PRIVATE to a new
   private directory. Stop on any command failure.

```sh
uv run --offline --no-project python -IB "$WORKSPACE/scripts/workspace.py" check \
  --repo "$PRODUCT" --project "$PROJECT" --expect-map "$APPROVED_MAP_SHA256" \
  > "$PRIVATE/check.json"
```

3. Obtain an independent observation from the trusted coordinator. Read the
   current item, assignment and approved file scope, effective holds, writer
   inventory and full target commit together. Resolve any project alias to
   the verified workspace project. A projected dashboard or a previous agent's
   claims cannot establish these facts. Stop if they conflict or change.

## Compare

The sender supplies one UTF-8 JSON object on stdin. This example is fictional.

```json
{"version":1,"id":"DOC-1","project":"example/service","workspace_sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","head":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","owner":"Coordinator","revision":4,"state":"Active","held":false,"from_agent":"run-1","to_agent":"run-2","scope":["docs/api.md"]}
```

The coordinator supplies the following shape in `current.json`. The timestamp
below illustrates Unix seconds. Record the oldest observation time in the
fresh check, including writer coverage. Never refresh a cached timestamp.

```json
{"version":1,"id":"DOC-1","project":"example/service","workspace_sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","head":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","owner":"Coordinator","revision":4,"state":"Active","held":false,"from_agent":"run-1","to_agent":"run-2","scope":["docs/api.md"],"observed_at":1800000000,"writers":[]}
```

Each input is at most 32 KiB. Use exact fields, a positive portfolio revision,
an unheld Active or Review item and an ordered list of 1 to 128 distinct
repository-relative file names without globs or traversal. Owner identifies
the accountable item owner. The two agent IDs identify distinct attempts.
Only a confirmed empty writer list passes. A missing list, any writer or an
observation outside the last 300 seconds blocks pickup.

Use the receiving attempt ID from the trusted launcher. Read HEAD from the
same receiving worktree immediately before comparison.

```sh
uv run --offline --no-project python -IB pickup.py --help
HEAD_ID=$(GIT_ALLOW_PROTOCOL="" GIT_NO_LAZY_FETCH=1 git --no-replace-objects \
  -C "$PRODUCT" rev-parse --verify 'HEAD^{commit}') &&
uv run --offline --no-project python -IB pickup.py --agent "$RECEIVING_ATTEMPT" \
  --head "$HEAD_ID" --workspace-check "$PRIVATE/check.json" \
  --current "$PRIVATE/current.json" < "$PRIVATE/handoff.json"
```

Exit 2 means refusal. On any failure, stop and reconcile with the coordinator.
For example, `"writers":["run-1"]` blocks even when every other field agrees.

Exit 0 means the supplied facts match. The helper cannot authenticate files,
verify clock accuracy, detect omitted writers, inspect dirty files or prevent
replay and races. The workspace check binds the checkout and map bytes only.
It does not verify knowledge contents. The host must enforce access, isolation,
scope and an exclusive reservation against the same revision before work.
Recheck after delays or changes. This comparison grants no write, dispatch,
publication or merge authority and makes no changes to the portfolio.
