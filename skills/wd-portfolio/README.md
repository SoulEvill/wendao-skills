# T3 portfolio

Version 1 records, version 2 workflow definitions by default. Tested on T3 Code 0.1.18.
Use the portable folder with a separate approved profile per server. No dependency
on Jira, a particular repository host, a personal account or mobile connectivity.

## Offline checks

Use uv and Python 3.11+ from this skill folder. Keep inputs and results private.

- [Catch up since a checkpoint](catchup.md) with `uv run --offline catchup.py --since "$SINCE" < snapshot.json`. Use a saved `wd.py snapshot` and an owner-supplied timestamp with a time zone.
- [Compare decisions, holds and work in progress with thread activity](pressure.md) using `uv run --offline pressure.py < snapshot.json`.
- [Find missing or conflicting targets](coverage.md) using `uv run --offline coverage.py < snapshot.json`. Include closed items.
- [Check intake](intake.md) for duplicate outcomes and ambiguous project names with `uv run --offline intake.py --snapshot snapshot.json < candidate.json`.
- [Check readiness](ready.md) against a full snapshot, confirmed owner availability, prerequisites and the global work limit.
- [Find overlapping or stalled writers](writers.md) with `uv run --offline writers.py --stall-seconds 900 < inventory.json`. Choose a threshold appropriate to the work.
- [Check a cross-agent handoff](pickup.md) against a fresh workspace check, the receiving checkout and the coordinator's independent writer inventory. A match reserves no work.
- [Check independent reviews](reviews.md) against the exact repository, base, head and required reviewers after each change.
- [Check GitHub Actions results](checks.md) against a pinned PR head. Specify the workflow, event and required jobs for each saved observation.
- [Compare a staged T3 release](release.md) with its reviewed tree, squash commit and separate PR and manual check results.

## What happens when a profile changes

`install.py --check` distinguishes a missing file from a matching definition
and rejects a different one. Before starting a workflow, `wd.py` compares the
installed file with the selected release rendered for the profile. If the
definition is missing or differs, it stops before submitting. Read-only status
remains available with a valid profile. This check covers the file on disk.
It cannot confirm what the server has loaded or suspend a scheduled run.

Each T3 home owns its deployment history. Omit `workflowGeneration` to keep
the original v2 file byte for byte. For a local change to bindings, model,
pulse, view or limit, set `"workflowGeneration": 1` in the private profile
if this is the first generation. Use this release's installer and helper
together. Earlier copies ignore the field. Follow the
[drain procedure](#change-a-workflow-and-roll-back) for every switch.

Use a JSON integer from 1 through 999999. All three workflows use
`1000 × workflowGeneration + public version`. Generation 1 makes v2 into
v1002 and generation 2 makes it v2002. Public versions 1 through 999 occupy
the last three digits, so a future public v3 stays distinct. Store keys,
receipts and the projection remain v1.

Record the highest generation used in each home privately. For each new
rendering, including a source upgrade after opting in, choose a higher
generation than any used there, even after rollback. Never reuse a workflow
version for different bytes or reset the counter. Check previous deployments
for collisions before opting in. The installer cannot check deployment history.

## Change a workflow and roll back

**Refuse hot replacement and any switch with pending work, even across a
restart.** On T3 0.1.18, removing v2 while a hold decision was open left
the original run `waiting` with `retired: true`. Restoring v2 allowed the
same run to finish. A visible question alone does not prove it can proceed.

1. Rehearse both directions on a disposable home with synthetic data. Keep the
   previous reviewed folder, private profile and exact rendered file together
   outside workflow discovery. Review the candidate source, profile and
   rendered versions for all three workflows. Require compatible
   record and receipt formats in both directions. Stop for a separate migration
   if either release cannot read the other's writes.
2. Freeze submissions on the approved host. T3 0.1.18 has no `--status queued`
   filter. Stop if you cannot rule out queued or scheduled starts during the
   switch. For the selected home run
   `t3 workflow list --status waiting --limit 500 --json` and repeat for
   `running` and `paused`. When stderr says more runs follow, repeat the same
   filter with `--before LAST_RUN_ID` using the last `runId` on that page.
   Check `wd-portfolio`, `wd-assignment` and `wd-pulse` together. Inspect each
   open run with `t3 workflow show RUN_ID --json`. A paused run also blocks
   the switch. Let the original version finish. Only the owner answers a hold
   decision. Never cancel or recreate a run to clear the list. If a run is
   retired, restore its exact release under maintenance before continuing.
   Stop if other pending versions would be displaced or coverage is incomplete.
3. Once all three lists are clear of portfolio runs, privately capture
   `t3 workflow store list portfolio/v1/ --json` and the original run IDs.
   Recheck all three lists and stop the server
   under exclusive maintenance. If new work could have started, restart with
   the old definition and repeat the drain. Preserve a supported host backup.
4. With the server stopped, move the old definition outside discovery. Select
   the matching reviewed folder and profile, then run the deployment checks
   and installer below against the same home. Require a matching `--check`
   after installation. On conflict stop and investigate. Never force overwrite.
5. Restart with submissions still frozen. Compare all item and evidence keys
   and values, including revisions and holds. Check prior run IDs. For each
   affected workflow use an approved fresh request and inspect its version,
   result and observable effect with `workflow show` and readback. Reusing a
   key can return an old result. A manual pulse proves only pulse behavior.
   Keep writes closed if the intended behavior cannot be verified.
6. To roll back, repeat the drain and checks using the **current** data.
   Restore the saved release, profile and definition while stopped. Verify
   the old behavior and every record added since upgrade before reopening.
   Reverting the store to an earlier snapshot would lose later evidence.

The disposable rehearsal changes the profile from v2 (limit 2) to
generation 1 (v1002, limit 1). With one held active or review item, v1002
must reject a second active item with `WIP limit`. Restored v2 must accept
it under a fresh key and retain evidence written by v1002. A manual pulse
and an unbound assignment refusal check the other two versions. Use these
probes only on synthetic data. The rehearsal excludes scheduled starts,
queued dispatch and simultaneous versions of one workflow.

## Deployment

Use Python 3.11+, Git and a reviewed local T3 CLI on a POSIX host. If the
host does not permit a workflow, stop at the offline checks. The CLI and
server must use the same local home. Review changes on a staging server
before an upgrade. No running server, profile, token or database ships here.

1. Review the source, including the TypeScript executed with server permissions.
   Enable Workflows on the selected T3 server. Keep trusted profiles and workflow
   definitions outside worktrees, writable only by the host owner. The host and
   all readers of the server-wide store must be in the same trust boundary.
2. Configure an owner-only profile at `$HOME/.config/wd-portfolio.json` on the
   approved host. Set absolute paths, get project IDs by registering the projects
   in T3 and reading their thread listings. Bind only the intended projects.
   The CLI must target this same T3 home. Use the approved T3 binary directly. Leave model unset to inherit project
   defaults. Start with pulse disabled. Only set view for an approved private
   directory (0700) whose readers may see all management summaries.
3. Check the profile first with `python3 -IB install.py --check "$HOME/.config/wd-portfolio.json"`.
   Verify the project IDs and source identity independently. Then run
   `python3 -IB install.py "$HOME/.config/wd-portfolio.json"` from this
   reviewed copy. It creates a definition or checks for an exact match. For
   an existing deployment follow the [upgrade procedure](#change-a-workflow-and-roll-back).
4. Confirm the boundary below before enabling any write. Install this folder under the approved skills directory as `wd-portfolio`.
   Use the coordinator checkout to run `python3 -IB /trusted/wd-portfolio/wd.py pulse`.
   Create one synthetic item using SKILL.md and verify it with get, then test
   stale writes, intervention and readback before connecting real data.

Example profile with fictional values

```json
{
  "home": "/srv/team/t3",
  "workflows": "/srv/team/t3/workflows",
  "cli": "/opt/approved/bin/t3",
  "coordinator": "Docs",
  "projects": {"Docs": "/srv/team/docs"},
  "bindings": {"Docs": "registered-project-id"},
  "limit": 2,
  "allowCliPayloads": false,
  "view": "/srv/team/private/wd-portfolio-view.json",
  "pulse": false
}
```

The `view` setting is required for offline coordinator reads and the text roadmap. It is the full path to a file named `wd-portfolio-view.json`.
Create its parent directory first with mode 0700. Keep the profile file at mode 0600.
T3 replaces it after successful writes and every pulse. It omits evidence
bodies, thread IDs, provider transcripts and credentials. The owner and next
action still contain private information. It is a timestamped projection.
Refresh it after direct administrative changes. A failed publish may leave a
committed change and a stale projection. Inspect the run, read the live item and
resume the original failed step. Do not blindly launch a replacement.

## Confirm the boundary before writes

T3 CLI 0.1.18 passes workflow input as command-line arguments. Other processes
with permission to inspect arguments could see the text. The default profile
refuses workflow writes, including the initial pulse. Only set
`allowCliPayloads` to true in a private profile after the owner confirms a
single-trust execution environment with appropriate process isolation and
allows this transport. Never include secrets or sensitive payloads. If that
condition fails, keep the tools read-only. A separate hosted workflow is a
separate trust decision.

Use one binding per Git repository. The coordinator must run in the exact
bound checkout. If T3 creates a new coordinator worktree, the owner may
add its canonical root to the profile's `readCheckouts` array after checking
it belongs to the same repository. This permits only `view` and `roadmap`
there. Remove the entry before reusing a checkout path. Keep workers outside
the coordinator checkout. Leave `allowWorkerReports` off unless the owner
trusts workers with store access. Pass results back to the coordinator.
Routing checks cannot prevent a user with direct access from reading the store.

## Use the installed coordinator

After approval, use the standard CLI with the reviewed local checkout as
its source. Install only for the approved account and clients. For example,
from the release root with the approved version of the CLI available locally
run `npx --offline skills@1.13.1 add . --skill wd-portfolio --agent codex -g`.
If the CLI package is absent
from the approved cache, request it through the normal software mirror or
have the administrator stage the entire reviewed `wd-portfolio` folder as a
unit under the authorized discovery root, outside project checkouts. Do not
use an unreviewed network fallback. Pin the installed bytes and check them
against the reviewed folder before use. Keep the profile and
workflow outside editable project checkouts.

In the coordinator checkout, run the installed `wd.py` with `python3 -IB`
and a command from [SKILL.md](SKILL.md). Start with a local smoke item.
Use `pulse` to refresh, `roadmap` for sequencing, `repos` for activity and
`html` for an offline export in an owner-only directory under umask 077.
Ask the pinned thread for a fresh reply. The pulse never edits old messages.
For authorized acknowledgments see [status exchange](exchange.md).

The optional private `wd-roadmap.json` beside the profile groups work by
ID without duplicating status. For example, after creating DOC-1 use

```json
{"version":1,"tracks":[{"name":"Pilot","goal":"Verify one change","phases":[{"name":"Check","items":["DOC-1"]}]}],"after":{},"related":{}}
```

Unmapped items remain visible. A missing ID is a coverage gap. The optional
`after` map lists prerequisite IDs by task. It guides planning without
authorizing or scheduling any execution.

## Where the work lives

The private roadmap layout can map an ID prefix to a category and an exact
work item to one or more targets. Each location requires all five fields.
Use an empty skill string only for a non-skill target. Use a separate row
for documentation or another skill. For example, two parts of one change
can be in different places.

```json
{
  "version": 1,
  "categories": {"UI": "Interface"},
  "locations": {
    "UI-1": [
      {"scope":"Local setting","repo":"No repository","component":"Preview","skill":"","path":"Settings / Preview"},
      {"scope":"Local branch","repo":"Team tools","component":"Preview adapter","skill":"sample-preview","path":"skills/sample-preview"}
    ]
  }
}
```

Keep paths relative to their repository or use an application settings
breadcrumb. These labels are displayed as text, never opened or executed.
All readers of the coordinator layout and exported HTML can see them. Keep credentials, home
paths, customer names and private identifiers out. Change the trusted
layout at its source and refresh the local copy. A missing location for a
tracked ID appears as a gap once the locations map is present.

The local map describes targets. The Workflow Store owns state and evidence.
Use `get ID` to see both on the trusted host. Restricted `view` and `roadmap`
read the private projection plus current labels and omit evidence bodies.
Use an evidence report for the actual setting, document or change, the
revision or deployment scope, and verification. Do not infer a publication
or installation from a target label, checkout or branch name.

## Dashboard freshness

The offline HTML shows the host snapshot time and the management view time
separately. The difference measures when each was generated. It cannot tell
you whether their contents agree. A missing, stale, unsafe or unreadable
projection leaves the view time unknown. Opening the export never updates it.

To compare revisions, use the normal [report command](SKILL.md#write-protocol)
with one observation per event. Identify the PR or target with the event and
link. For example, this synthetic report records a passing CI run and a
different squash commit. Installation and separate tests remain unknown.

```json
{"op":"report","id":"DOC-1","revision":5,"event":"pr4-check1","link":"https://example.org/pr/4","thread":"","summary":"WD-REV1 prHead=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa ci=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa ciResult=passed squash=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}
```

Start the summary with `WD-REV1` and separate fields with single spaces.
Use each field at most once. Supply full 40-character lowercase Git commit
IDs and omit unknowns. The work item's numeric revision is separate.

| Field | Evidence to record |
| --- | --- |
| `prHead`, `reviewed` | Observed PR head and the exact commit reviewed |
| `ci`, `ciResult` | Commit checked by CI and optional result of that run (`pending`, `passed`, `failed`, `cancelled`, `skipped`) |
| `tested`, `reported`, `passed` | Commit actually tested, commit named in the test report and commit with an explicit passing result |
| `squash`, `installed` | Squash merge commit and revision observed on the target host |

The dashboard compares only fields in the same report. Include the relevant
baselines again in a follow-up. A different squash commit is expected.
Installation is compared with that commit. A match means the reported IDs
agree. Check the linked evidence before relying on a result. Free text and
malformed reports stay visible as text and supply no revision comparisons.

## Authority and concurrency

The T3 store holds one item per ID and append-only evidence by event ID.
Priority or scope changes use the current revision. Hold takes precedence over a
concurrent update. Releasing a hold waits for an explicit T3 answer. Children
must be resolved before closing a parent. A worker can attach earlier evidence
without closing the current revision. A hold blocks future dispatch reservations.
Already reserved work, paused runs and manual T3 launches need separate attention.
Check them before resuming anything. Never consider a passing test a merge grant.

The workflow stores are shared by privileged callers. Project checks prevent
routing mistakes. They do not create per-row authorization. T3 administrators can
change the underlying records. Never place untrusted contributors on an owner
server. Use separate environments when permissions differ. Keep secrets in the
approved runtime. A workflow agent runs supervised and receives a read-only
instruction. Its prompt does not enforce file or network isolation. Use managed
runners for execution requiring those controls.

One project is the primary execution target for an item. Other projects can
contribute via linked threads and evidence. Use a child item to delegate into
another project. Logical categories without a matching binding can be tracked
without execution. The selected project model is optional. No external writes,
PR approvals, webhook, network polling or automatic merges are configured.
A six-hour pulse when enabled checks owner decisions, waits, holds and active
items without links or with a plan older than one day. It makes no model calls.
Scheduling requires an online server. Verify first-run timing and restart
behavior on the target host. There is no background delivery to an external chat.

## Verification and recovery

Run the tests from the repository root. Set PORTFOLIO_TEST_T3 to an absolute T3
binary to exercise a disposable server including simulated release of a synthetic
hold. No personal session is reused. Never point a disposable test at live state.
Preserve T3's supported server backup before upgrades. Recover on a separate
server first. Never write directly to T3's SQLite files. A static export cannot restore later evidence.
