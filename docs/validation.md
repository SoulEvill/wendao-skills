# Validation status

Package checks and [review fixtures](../tests/README.md) include a repeatable
comparison of one PR under three evidence conditions. The checks verify packet
isolation and revision binding. A human or a separate evaluator must assess
model responses.

## What must be verified

Start with the smallest user-visible result that would disprove the change.
Reproduce a failure on the old revision and keep a valid alternative beside it.
Record the source revision, inputs, host, command, observed result and gaps.
Use [the local checks](../scripts/verify.py) before requesting review.
The runner uses temporary homes and Git fixtures, filters the inherited environment
and limits Git transports to local files. This isolates test state. It gives the
process the permissions of the current user. Run untrusted changes on an approved
isolated worker with no live credentials.

Test the executable on disposable checkouts, including a wrong input for
every claim. Keep expected results and private notes outside the reviewer input.

| Operation | Observable result | Negative control |
| --- | --- | --- |
| Register | Exclusive creation, correct checkout and fingerprint | Wrong mount, drift, duplicate field or failed route case leaves no new map |
| Select evidence | Exact ordered documents and explicit gaps for the changed paths | Plan, retired task and adjacent project stay out of ordinary reads |
| Deliver review | Freeze the comparison, compare paths and local Git bytes, then emit | Reject missing paths, spoofed text, wrong pin, extra fields or writer notes before delivery |
| Judge a change | Reproduce the consequence, cite the applicable rule, separate unknowns | Repeat on a permitted variant and one missing the rule |
| Capture feedback | One open record, identical installed files, clean and unchanged version | A record cannot publish an edit |
| Upgrade a portfolio workflow | After draining, fresh runs enforce each version's WIP limit and rollback retains new evidence | Removing v2 with a decision pending marks the run retired. Restore v2 and complete that same run. |

For a consequential or ambiguous finding, use a fresh reviewer with the verified
diff, scoped evidence and acceptance tests. Withhold the writer rationale and the
answer key. Require a concrete counterexample or counterevidence. A model can
challenge the reasoning. It cannot override a failed deterministic check or grant
publication authority. Record unresolved disagreements for a person. Add a
failing fixture before changing behavior, then rerun the positive and negative
controls. This is a procedure, not an automatic judge service.

## Keep instructions short

When feedback recurs, fix the layer that owns the failure. Correct an inaccurate
fact in knowledge. Add a missing path and expected route to the workspace.
Fix a repeatable procedure in its skill and add a counterexample. Leave deployment,
permissions and credentials with the host owner. Keep comments that explain a
constraint or decision a reader cannot reconstruct.

Remove duplicated mechanical guidance only after a test catches a violation.
For a disputed judgment rule, freeze tasks and acceptance criteria first. Compare
fresh runs with the rule, without it, and with minimal guidance. Use at least
three runs per condition. Check actual document access. Blind reviewers to the
variant and compare observable outcomes, misses, false blockers and rework.
Keep the rule if evidence is mixed. Never remove an authorization boundary in a trial.

## Widen coverage when the risk changes

The [workflow](../.github/workflows/ci.yml) uses Linux for the full suite and
networked install. Trigger the native jobs manually before changing platform
assumptions or releasing. macOS adds the system Bash. Windows exercises packaging,
CLI startup and preview parity only. Both run Python 3.11 and 3.14. A skip or
empty discovery requires investigation. Report the actual completed jobs.

Before enterprise use, rerun in the approved container on the target mount
with disposable identities. Test allow and deny paths for permissions, verify
the intended provider and exact model, then require the independent review and
native jobs matching the supported deployment. Protect the required checks
outside the branch under test. Keep environment-specific controls outside skills.

The design draws on Cursor's [instruction audit](https://github.com/cursor/plugins/blob/main/pstack/skills/no-prose/SKILL.md),
[comment review](https://github.com/cursor/plugins/blob/main/pstack/skills/no-comments/SKILL.md)
and [behavior verification](https://github.com/cursor/plugins/blob/main/pstack/skills/create-verification-skill/SKILL.md),
and T3's [isolated app exercise](https://github.com/pingdotgg/t3code/blob/main/.agents/skills/test-t3-app/SKILL.md)
and [on-demand Windows testing](https://github.com/pingdotgg/t3code/blob/main/.github/workflows/windows-tests.yml).
These are upstream references. No third-party skill is bundled.

## Release evidence

For each proposal attach verification to the exact revision in the pull
request. Record installed client checks, OS and Python versions and whether the
two disposable T3 tests ran. The examples below document previous runs.
Use [the current procedure](../CONTRIBUTING.md#checks) for a new revision.

## Executed checks

### Five-skill candidate on Apple silicon, January 1, 2027

At b41e974, Python 3.12.8 passed 85 package tests, 19 review tests, the
simulator check and 246 feedback checks. The ordinary offline suite ran
38 portfolio tests and skipped both native server exercises. A separate
run with `PORTFOLIO_TEST_T3` set to the absolute T3 0.1.18 CLI ran all 40
portfolio tests without skips. The installation check compared individual
and combined installs in temporary projects. It did not sign into clients.

The native exercises use disposable servers to check workflow state,
concurrent updates, holds, restart recovery, assignment refusals and a
manual exchange between isolated profiles. They do not prove successful
model-based investigation, live account permissions or external delivery.
The standard CI job does not provision T3. Re-run the [native checks](../tests/README.md)
on the proposed commit and record its results separately. Linux and Windows
support require their own native results.

### Four-skill candidate on Apple silicon, December 30, 2026

A clean installer check compared four independently installed packages for
Codex, Claude Code and Cursor with the source tree. The earlier baseline
on Python 3.11.12, 3.12.8 and 3.14.2 passed 63 package checks, 16 PR fixtures and
213 feedback checks. The portable subset ran on all three. Removing, skipping
or failing a suite in a temporary copy produced a nonzero status in each case.
The old validator admitted eight malformed dependency cases. All eight now
fail validation. The host test used temporary directories. No new native
Windows or Linux job, managed container or live cross-provider run is claimed.

Regenerate the standalone offline functions with
`python scripts/build_workspace_contract.py` after changing the reader's
binding or routing code. Package tests check for drift. No live workspace map
or provider configuration belongs in the skill package.

### December 30, 2026

The three-skill catalog was checked in a disposable Linux profile with synthetic
data. No personal notes, accounts or live reviews were needed.

| Check | Result |
| --- | --- |
| Package validation | Three skill folders, metadata and documentation links passed. |
| Python tests | 45 package and context tests plus 16 existing PR fixture tests passed. |
| Meta Skill Loop | 209 checks passed, including launcher migration and preservation of history. |
| Installation | The skills CLI 1.13.1 installed the local packages separately and together for Cursor, Claude Code and Codex. Installed files matched source. |
| Handoff | The README example worked from the product checkout and a linked worktree. The reviewer received guidance without the plan. |

The migration check initialized the standalone release in a temporary home,
recorded synthetic feedback, switched the launcher and verified the same data.
This run did not exercise macOS, mobile pairing or model selection.

### September 28, 2026

| Check | Result |
| --- | --- |
| Package metadata and local links | Passed for `wd-pr-review` and repository documentation. |
| Package validator regression tests | All 16 tests passed, covering discovery, naming, READMEs, code examples, and real links. |
| PR-review fixture tests | All 16 tests passed. |
| Installation using `npx skills@latest` | Passed for every catalog skill and a temporary catalog with flat and grouped skills. Cursor, Claude Code, and Codex installations matched source files. |

The installer uses `.agents/skills/wd-pr-review` for Cursor and Codex, and links
`.claude/skills/wd-pr-review` for Claude Code. Global installations are not modified.
GitHub Actions runs the package validator, fixture tests, and installation check.

The fixture tests cover the example code and supplied contexts. They do not prove
that a model will find the defects, follow the instructions, or produce a good
review. The installer check does not launch the clients. No model accuracy or
cross-client review-quality score is claimed.

See [test instructions](../tests/README.md) for commands and fixture details.
