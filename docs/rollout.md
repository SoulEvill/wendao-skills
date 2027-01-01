# One release, separate environments

Use one reviewed release for all five skills. Pin the Git commit in
the deployment record. Mirror the reviewed source through an approved
channel when direct GitHub access is unavailable. Keep each organization's
notes, app, workspace map, feedback, identities and provider state in its
own environment. Never transfer home directories, Git histories of private
projects, raw transcripts, phone pairing material or local session receipts.

## Replace the previous context reader

The catalog now has one context reader, `wd-context`. For an existing host,
inventory the old `wd-project-context` installation and any customizations before
replacing it. Stage the new release separately. Update launch commands, provider
links, review routes and any pinned map digests that refer to the old path.
Remove the previous installation using its original manager. No alias is provided.
Check each client lists one reader. Re-run registration checks, start a new
session for each changed map and verify an ordinary review and an explicit read.
Keep the existing private Git store. No knowledge history rewrite is required.
To roll back, restore the previous release and its matching host configuration
together.

## First run

Use a fresh checkout or unpacked release outside the application. On macOS
or Linux use Python 3.11 or later for acceptance, and Git with support for
`worktree list --porcelain -z`. Run this from the release root before connecting
a provider. The tests use only the standard library and temporary Git repos.
Use a clean shell without an existing workspace or session override.

```sh
python3 -IBS -m unittest discover -s tests/package -p test_workspace.py -v
```

Require a nonempty run ending in OK. This exercises a primary checkout, a
linked checkout, a read-only parent, separate session storage, a pinned
reader and an independent verifier. Malformed maps, incomplete history,
partial path coverage, writer notes and altered evidence must fail. The
test simulates the layout. Recheck permissions and denied operations on
the actual deployment before enabling automation.

Install only the required directories under `skills/` in a trusted agent
skill root. With a policy-approved skills CLI, use the reviewed local
checkout as the source. Omit clients you do not use. Run global installation
only in the intended user profile. An administrator can provision the same
directories from a read-only image without npm. Review the [catalog](../README.md#skills)
against the list below before installing the complete collection. To install
a subset, replace `'*'` with the approved names separated by spaces.

```sh
npx skills@1.13.1 add "$PWD" --list
npx skills@1.13.1 add "$PWD" --skill '*' --agent cursor claude-code codex -g
```

## Host contract

| Owner | Responsibility |
| --- | --- |
| Operator or container | Install trusted tools. Mount the primary checkout and its linked worktrees, read-only knowledge and approved map. Control credentials, filesystem access and permitted commands. |
| Workspace | Validate the project binding, path cases and map digest. Verify review evidence against base, head and knowledge commits. |
| Context | Select applicable rules, explain gaps and optionally pin a task. Only an explicit writer request loads a working note. |
| Reviewer | Use the verified evidence and a frozen diff. Report reproducible findings, uncertain assumptions and missing checks separately. Draft only. |
| Feedback | Capture a requested procedure correction. Prove a change with a regression case before proposing an update. Keep local feedback private. |
| Portfolio | Coordinate work across explicitly registered projects on one T3 server. Keep the board, reports and host bindings private. |

Start with [the map](../skills/wd-workspace/assets/workspace.json) and
[expected routes](../skills/wd-workspace/assets/routes.json). Replace sample
names and paths with local values. Review the map and cases together.
Use the [registration procedure](../skills/wd-workspace/references/contract.md)
outside the product. For the initial pilot use separate full local Git
checkouts. Store durable rules in `packs/`, active plans in `work/tickets/`
and a current queue in `work/tracking/`. Retire task bindings deliberately.
Git history is an audit trail. A routing filter is never an access control.

The trusted launcher receives absolute paths for the installed skill root
(`SKILLS`), product (`PRODUCT`), map (`MAP`), route cases (`ROUTES`) and
private state (`STATE`). Pre-create STATE outside every checkout, owned by
the execution user with mode 0700. Supply PROJECT and APPROVED_MAP_SHA256
from the operator's approved configuration. Do not compute the approval
from an unreviewed input. Run this after mounts and before any agent starts.

```sh
set -eu
export CONTEXT_WORKSPACE="${MAP:?}"
export CONTEXT_EXPECT_MAP="${APPROVED_MAP_SHA256:?}"
export CONTEXT_SESSION_DIR="${STATE:?}"
python3 -IB "$SKILLS/wd-workspace/scripts/workspace.py" check \
  --repo "$PRODUCT" --project "$PROJECT" --expect-map "$CONTEXT_EXPECT_MAP" --cases "$ROUTES"
python3 -IB "$SKILLS/wd-context/scripts/brief.py" --repo "$PRODUCT" --check
```

The first check proves the binding. The second reads default guidance and
hides its text. Pass the same settings to the trusted reader at runtime.
An isolated startup shell cannot export settings into an unrelated process.
Registration creates a private map (0600). For another execution identity,
provide a read-only copy readable by that user. Use checkouts owned by the
execution user where possible. If Git reports unsafe ownership, have the
administrator verify ownership and approve only the exact trusted directory
in the execution user's global or system Git configuration. Never trust all
paths. Git settings supplied through environment variables are filtered.
Use a separate trusted coordinator clone when a writer can change Git metadata.

Block launch on failure in the trusted supervisor. Keep repository-defined
hooks outside this trust boundary. Provision the same interface in a dev
container through the organization's own image and launcher.

## First work session

1. Ask for a preview of one mapped file and one unknown path. Confirm only
   expected rule names appear and the unknown path is flagged.
2. Give the writer a named snapshot and a separate writable worktree.
   Record a failure case and a permitted alternative before editing.
3. Freeze base and head. Have the trusted coordinator follow the
   [evidence checklist](../skills/wd-workspace/references/review.md) using
   the same approved map, exact knowledge revision and every changed path.
   Give a fresh reviewer the verified evidence and diff only. Exclude
   the writer's notes and answer key. Use another approved model when available.
4. Reproduce findings and verify valid alternatives. A model cannot waive a
   failing check. Record time to a reviewable change, human interruptions,
   missed defects, false blockers and rework before measuring volume.

## Optional T3 Code

Use an approved [CLI install](https://t3.codes/docs/install) and the host's
approved coding providers. Start in the environment that owns the checkout.
For a foreground local server, use a fresh private T3 data directory outside
the repositories and reserve an unused port. Keep the server on loopback.

```sh
t3 serve --base-dir "${T3_DATA:?}" --host 127.0.0.1 --port 3773 "$PRODUCT"
```

Use the local pairing URL privately. Verify provider login and actual model
with a synthetic task in a fresh thread. Start supervised. The execution
environment owns any auto-mode decision. No personal account, remote relay,
desktop installer or phone is required by the skills. If T3 is unavailable,
run the four provider-independent skills directly in an approved client.
The optional [portfolio](coordination.md) needs T3 Workflows for live tracking.
It ships in the same release, with a separate server deployment and explicit
approval for writes or scheduling. Keep one coordinator
thread per outcome, one worktree per writer and a separate reviewer.
A thread title or group never selects a policy, session or privilege.

Study [Cursor's verification approach](https://github.com/cursor/plugins/tree/main/pstack)
for turning repeated failures into checks. Review [tstack](https://github.com/t3dotgg/tstack)
upstream before adopting individual workflows. In particular, review loops
can require other providers, catch-up can change work, and PR automation can
write externally. Start without these extensions. No fork or imported
third-party skill is required.

Roll back by restoring the previous approved skill set and associated map
as a unit. Start a fresh thread and rerun the checks. Keep prior snapshots
with their original bindings. Never rewrite old receipts to force a match.
