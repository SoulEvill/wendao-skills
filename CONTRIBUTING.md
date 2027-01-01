# Contributing

Each installable skill lives at `skills/<name>/` or `skills/<group>/<name>/`.
Include `SKILL.md` with `name` and `description` frontmatter and a `README.md` for
people. Names start with `wd-`, match their folders, and are unique across the catalog.
A group has no `SKILL.md`; deeper nesting and skills containing other skills are not supported.
Use `references/`, `scripts/`, or `assets/` only when the workflow needs them.
Every runtime local reference must resolve inside that skill folder.

Add a one-line entry linking the skill's README from the root catalog. Keep
instructions specific to the workflow and portable across clients. Host model
selection, effort settings, delegation, authentication, and publishing permission
are separate capabilities.
Follow the [script conventions](AGENTS.md#scripts-inside-skills) for bundled scripts
and published tools.

## Propose a change

Open an issue or pull request here with the skill name in the title. Describe
the smallest example that reproduces the problem, the expected behavior and
what you tested. Use synthetic examples. Keep feedback logs, chat transcripts,
workspace maps and credentials private.

For example, a Meta Skill Loop change belongs in
[skills/wd-meta-skill-loop/](skills/wd-meta-skill-loop/README.md) with a
regression check in [tests/meta_loop/](tests/meta_loop/run.sh). The standalone
repository remains available to existing users. Submit new work here so the
two copies do not require parallel edits.

## Keeping a skill portable

Keep its runtime files together and its tests specific to that skill. A change
to one skill must work without another catalog skill installed. If a skill
later needs independent releases, retain its install name and data format,
move its folder and tests with the license, and verify a fresh install and
an upgrade from the catalog. Document the new source here before retiring
the catalog copy. Existing users can then switch on their own schedule.

## Checks

```sh
uv sync --locked
uv run --locked python scripts/verify.py
bash tests/package.sh
```

The package check discovers every skill and uses the real skills CLI to install and
compare it with its source in a temporary project for Cursor, Claude Code, and Codex.
It does not install into your global skill folders, run a model, or publish a review.

For changes to review decisions, use a relevant fixture or a bounded manual review
exercise. Fixture tests verify the example inputs, not the model's review quality.
Keep expected answers out of reviewer input and record what was actually checked.
See [test instructions](tests/README.md).

## Publishing

Use the [rollout guide](docs/rollout.md) from the exact reviewed revision.
The default branch can differ from a release candidate. Re-run verification
after each revision and attach results to the pull request with the full commit,
platform, commands and skipped checks. For native T3 coverage run
`uv run --locked python scripts/verify.py --t3 "$APPROVED_T3"` with a trusted
absolute binary path. Use disposable profiles. Keep personal settings out of
the evidence. Merge and tagging are separate decisions. No npm publication is needed.
