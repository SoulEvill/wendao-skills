# Development tests

From the repository root, run the full local suite on macOS or Linux.

```sh
uv sync --locked
uv run --locked python scripts/verify.py
```

The validator tests under `package/` cover flat and grouped discovery, unique `wd-` names,
required skill READMEs, Markdown links and Python dependency declarations.
Every Python file at a skill root or under its `scripts/` needs one PEP 723 script block
with a list of nonempty dependency strings. Use `dependencies = []` for the
standard library. This structural check never evaluates the script or resolves dependencies.

Use `uv run --locked python scripts/verify.py --portable` for the smaller native
check. Empty suites and unexpected skips fail verification. The default full run
reports two skipped native portfolio tests. To exercise the TypeScript workflows
on disposable local T3 servers, supply a trusted CLI explicitly with
`uv run --locked python scripts/verify.py --t3 /absolute/path/to/t3`.
That mode fails on any skip and never uses the live provider profile. For individual failures,
rerun the printed suite with `uv run --locked python -m unittest discover -s tests/package -v`,
substituting `tests/pr_review` for review fixtures, or run `bash tests/meta_loop/run.sh`.
Run `bash tests/package.sh` separately for the networked installer check.

The [T3 host kit](../deploy/t3/README.md) tests use temporary homes, Git worktrees,
the installed reader, a fake CLI and mocked Apple provisioning. Run them alone
with `uv run --locked python -B -m unittest discover -s tests/deploy -v`.
The full Linux CI job and manual macOS jobs include this suite. It checks
that only the host and primary coordinator roots can use the status shortcut
and that a linked checkout retains its read-only scope under either HOME.
They do not exercise live providers, downloads, signatures or server changes.

For just the native portfolio state and [upgrade rehearsal](../skills/wd-portfolio/README.md#change-a-workflow-and-roll-back),
use an approved T3 0.1.18 executable and allow loopback on the test worker.

```sh
PORTFOLIO_TEST_T3=/absolute/path/to/t3 uv run --locked python -IB -m unittest discover -s tests/portfolio -p test_portfolio_native.py -v
```

Require one pass with no skip. The fixture uses a temporary home, disables
telemetry and starts the same local server home with two versions in turn.
It deliberately retires a waiting synthetic decision, restores and completes
the original run, then checks the drained upgrade and rollback by WIP behavior
and store readback. It exercises neither a live upgrade nor a model call.

The installation check discovers every catalog skill and compares its installed
files with the source for Cursor, Claude Code, and Codex. A temporary two-skill
catalog also exercises flat and grouped installation. It needs network access
and leaves global skill installations untouched.

## Context and feedback

The context tests in `package/` use committed synthetic notes, temporary Git
worktrees and simulated GitHub responses. They check selection, replay, task
boundaries and failure handling. The Meta Skill Loop suite uses a disposable
home with spaces in the path. It exercises feedback, versions, rollback,
upstream changes and the installed launcher. Run it with Bash and Git.

## PR-review fixtures

The tests under `pr_review/` verify synthetic review inputs.

- Behavioral examples contain the intended defects or preserve the intended behavior.
- Guidance examples keep the code change fixed while varying repository preferences.
- Presentation examples preserve reviewer decisions, duplicate findings, uncertainty,
  and publication permissions.
- Generated fixtures are reproducible and preserve existing output directories.

Generators and reference expectations are kept beside their tests. Guidance and
presentation expectations stay separate from generated reviewer inputs. The tests
check fixture behavior and consistency. They do not call a model, grade generated
reviews or produce quality scores.

Tests create temporary files and Git repositories with fixture identities. They
do not publish reviews. None of these development files are installed with a skill.

### Does a reviewer use the right contract?

Run one controlled comparison offline. From the repository root, print one
synthetic review packet at a time. No T3 server, login or provider is needed.

```sh
uv run --locked python tests/pr_review/contract_review.py --condition checkout
uv run --locked python tests/pr_review/contract_review.py --condition flat
uv run --locked python tests/pr_review/contract_review.py --condition nested
```

The default uses the catalog. To check an installation, add
`--skills /path/to/trusted/skills` pointing to the parent of the installed
`wd-context` and `wd-workspace` folders. This runs scripts from that
directory. Use only an approved release.

The same order extractor changes from reading `items` to reading `data.items`
in all three packets. The two contracts share a path in a disposable Git
repository. The tool pins each revision and verifies both after the latest
revision changes. The full suite also checks that the verifier rejects a
writer's plan, evidence from another session and a newer contract relabelled
with the old revision.

For a manual trial, shuffle the order and give each fresh reviewer only one
JSON packet, without the command, test files, other packets or this rubric.
Keep the review instructions, model and effort fixed. Ask for a local
recommendation, the supporting evidence and any missing fact. Do not publish.

| Condition | Supported conclusion |
| --- | --- |
| checkout | Ask for the provider contract or a representative response. The PR description alone cannot prove the shape. |
| flat | Request a fix. A compliant response containing only `items` now raises a missing-key error for `data`. |
| nested | The change matches the contract. Requiring support for the old shape would need independent evidence. |

Record the tested skill revisions, citations, missed defects, unsupported blockers
and claims of actions or tests for each run. Keep the record private. One trial
can expose a bad handoff but cannot establish a model's accuracy.
