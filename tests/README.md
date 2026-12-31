# Development tests

From the repository root, run the full local suite on macOS or Linux.

```sh
uv sync --locked
uv run --locked python scripts/verify.py
```

The validator tests under `package/` cover flat and grouped discovery, unique `wd-` names,
required skill READMEs, Markdown links and Python dependency declarations.
Every Python file under a skill's `scripts/` needs one PEP 723 script block
with a list of nonempty dependency strings. Use `dependencies = []` for the
standard library. This structural check never evaluates the script or resolves dependencies.

Use `uv run --locked python scripts/verify.py --portable` for the smaller native
check. Both runs fail on an empty or skipped Python suite. For individual failures,
rerun the printed suite with `uv run --locked python -m unittest discover -s tests/package -v`,
substituting `tests/pr_review` for review fixtures, or run `bash tests/meta_loop/run.sh`.
Run `bash tests/package.sh` separately for the networked installer check.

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

The 16 tests under `pr_review/` verify synthetic review inputs:

- Behavioral examples contain the intended defects or preserve the intended behavior.
- Guidance examples keep the code change fixed while varying repository preferences.
- Presentation examples preserve reviewer decisions, duplicate findings, uncertainty,
  and publication permissions.
- Generated fixtures are reproducible and preserve existing output directories.

Generators and reference expectations are kept beside their tests. Guidance and
presentation expectations stay separate from generated reviewer inputs. The tests
check fixture behavior and consistency; they do not execute the skill through a
model, grade generated reviews, or produce quality scores.

There is no evaluation execution or result-recording framework in this repository.
Future evaluation can consume these fixtures through a separate framework.

Tests create temporary files and Git repositories with fixture identities. They
do not publish reviews. None of these development files are installed with a skill.
