# Workspace contract v1

This skill issues the portable subset of reader v1. The reader still accepts older
local maps with implicit fields. New maps require an explicit integer version,
project, checkout, source, and areas including project. Reject unknown versions,
fields or duplicate keys. A future incompatible format needs a new version and
an explicit migration. A Git revision identifies content. A SHA-256 fingerprint
identifies the exact map bytes, including formatting.

Use [the sample](../assets/workspace.json) as data. The common parent holds
workspace.json, the primary service checkout and the independent knowledge
checkout. Put the map under operator control outside product worktrees. All
local paths in this portable profile are relative to that parent. Avoid links,
absolute paths, dot segments and secrets. Linked product worktrees resolve the
registered primary checkout. Require one source, either git plus ref or github
plus branch ref. Remote access belongs to the separately configured reader.
A check confirms structure and local identity, never remote access or note contents.

An area has an on list and nonempty docs list. A trailing slash matches descendants.
Other paths match exactly. No globs. A reader without paths uses project. With
paths it selects only matching areas, in map order, and deduplicates documents.
Choose Markdown or text files under packs/. No more than 12 per selection and
32 KiB in total. Tasks are optional and point into work/. Use work/tracking/
for a live roadmap and work/tickets/ for short-lived plans. Neither is a
default reviewer source. Use an explicit roadmap task for status. When a task
ends, record durable conclusions separately, remove the binding on a planned
map rollover, then retire the working note under the owner's retention policy.
Removal does not erase Git history, old pins or past messages.

## Registration

For the sample, run from the trusted parent. SKILL is the absolute installed
skill directory. Replace example IDs and cases with approved values.

```sh
python3 -IB "$SKILL/scripts/workspace.py" init --project example/service \
  --repo service --workspace "$PWD/workspace.json" --cases "$SKILL/assets/routes.json" \
  < "$SKILL/assets/workspace.json"
```

Only a validated map with passing supplied cases is created. Existing files
are never replaced. This creates no repository, secret, credential or note.
For changes use a separate proposed path and compare cases before adopting.
Map changes invalidate prior session bindings. Preserve the original map to
replay those sessions in an approved profile. Never rewrite a receipt.

## Optional host or dev container preflight

The enterprise bootstrap owns installation, identity, mounts and its execution
policy. Mount the trusted parent layout at a host-specific location. Set
CONTEXT_WORKSPACE to the absolute map inside that environment. From a trusted
post-mount step, call the same check with a project ID and expected fingerprint
from the operator. A nonzero exit blocks launch in a host that enforces the hook.

```sh
python3 -IB "$SKILL/scripts/workspace.py" check --repo "$PRODUCT" \
  --project "$PROJECT" --expect-map "$APPROVED_MAP_SHA256" --cases "$ROUTES"
```

The hook is a command invoked by the host. No hook names, credentials or shell
commands appear in workspace.json. Use a writable private profile for receipts.
Export `CONTEXT_EXPECT_MAP` from the approved digest in the trusted launch
environment for the reader and workspace checks. The explicit flag and the
environment must agree. Do not derive the expected fingerprint from an
unreviewed map at startup. For a read-only parent, set `CONTEXT_SESSION_DIR`
to a pre-created, real, absolute directory owned by the current user with mode
0700, outside both repositories and every registered worktree. Keep this directory private to that identity.
This option requires Git with `worktree list --porcelain -z` support.
The map's absolute path separates receipt directories. Moving the map or
changing the state directory requires a new session unless the host performs
a separately verified migration. Without the override, existing receipt locations
are unchanged. An untrusted checkout must never control this preflight.
