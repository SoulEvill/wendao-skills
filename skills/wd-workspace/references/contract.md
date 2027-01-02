# Workspace contract v1

This skill issues the portable subset of reader v1. The reader still accepts older
local maps with implicit fields. New maps require an explicit integer version,
project, checkout, source, and areas including project. Reject unknown versions,
fields or duplicate keys. A future incompatible format needs a new version and
an explicit migration. A Git revision identifies content. A SHA-256 fingerprint
identifies the exact map bytes, including formatting.

Use [the sample](../assets/workspace.json) as data. The common parent holds
the map, the primary service checkout and the independent knowledge
checkout. Put the map under operator control outside product worktrees. All
local paths in this portable profile are relative to that parent. Avoid links,
absolute paths, dot segments and secrets. Linked product worktrees resolve the
registered primary checkout. Require one source, either git plus ref or github
plus branch ref. Remote access belongs to the separately configured reader.
A check confirms structure and local identity, never remote access or note contents.

For both tools, `--workspace` takes priority over `CONTEXT_WORKSPACE`.
Without either override, look beside the primary checkout for exactly
`workspace.<primary checkout basename>.json`. For example, `service/` and
all its linked worktrees use `workspace.service.json`, while `worker/` uses
`workspace.worker.json`. Only an absent entry permits `workspace.json`.
An unreadable, malformed, linked or mismatched entry stops selection.
Never search for another map. All supplied fingerprint checks still apply.

## Optional managed map pin

On POSIX the operator can place `workspace.service.json.sha256` beside the
primary `service/` checkout in a trusted parent. Use a regular file owned by
the reader's effective user, mode 0400 or 0600, with no links. Store exactly
the 64 lowercase hex digits of the independently approved map SHA-256 with
an optional final LF. Protect the parent and pin against edits and deletion.
Only absence disables this check. On systems without POSIX ownership checks,
leave the file absent and use the launcher's digest controls.

The parent may itself be the root of a dedicated private operator repository
with its own `.git` directory. The owner may version the trusted map JSON
there. The pin must always remain untracked. Both tools
reject a pin in the index or HEAD, a linked worktree as the parent, or any
further enclosing checkout. The operator must verify the parent's purpose,
privacy and access controls. Never use a product repository as that parent.

Both tools derive this one location from the primary, even for `workspace.json`,
linked worktrees, different home directories and explicit map overrides.
The pin, supplied flag, environment digest and any session must all agree.
Review still requires its explicit digest. Verify with `check` and the intended
reader after provisioning. For rotation, pause readers, review the new bytes
and location independently, replace the pin and launcher digest together,
recheck and start fresh sessions. A digest covers bytes only. Protect map
paths, Git registration, tools and repository access separately.

## Areas and tasks

An area has an on list and nonempty docs list. A non-project area with an empty
on list is opt-in only. Select it by name with the context reader. No changed path
can activate it. A trailing slash matches descendants.
Other paths match exactly. No globs. A reader without paths uses project. With
paths it selects only matching areas, in map order, and deduplicates documents.
Choose Markdown or text files under packs/. No more than 12 per selection and
32 KiB in total. Tasks are optional and point into work/. Use work/tracking/
for a live roadmap and work/tickets/ for short-lived plans. Neither is a
default reviewer source. Use an explicit roadmap task for status. Reuse a
stable assignment slot by committing its next note and pinning a fresh named
session before another update. Always resume the slot with the assigned session
name. Retire unused bindings on a planned map rollover.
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

## Switch a route

Before upgrading, inspect the operator's named entry beside the primary
checkout. Without a path override, an existing entry takes effect on upgrade.
Stop if it is invalid or unapproved. Upgrade both tools together and keep
the original map and receipts in place.

If set, `CONTEXT_EXPECT_MAP` must match the approved target digest even
during `init`. If the named entry is absent, create it with `init` using
the named path and reviewed v1 data.

Use the intended launcher flags and environment for validation. A stale
path can pass `check` when the map bytes are identical.
For automatic selection, omit `--workspace` and unset `CONTEXT_WORKSPACE`.
Run `check` with the approved project, digest and cases from both primary
and linked checkouts. Once both pass, start a new pinned session with the
same launcher settings.

For rollback or historical replay, explicitly select the original map at
its original path, restore its approved digest and session directory, and
rerun the checks. Never rewrite receipts. To restore automatic default
selection, first verify that the default belongs to this checkout, then
move the named entry aside under operator control and recheck.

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
