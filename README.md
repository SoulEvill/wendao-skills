# Wendao Skills

Portable agent skills for thoughtful engineering. Install the workflows you need in
Cursor, Claude Code, Codex, or another client that supports
[Agent Skills](https://agentskills.io/specification).

For a new machine or an approved company environment, start with the
[portable rollout guide](docs/rollout.md). It includes a local acceptance
test, the host settings and a review exercise. No provider login is needed
for the acceptance test.

This is the home for new work on these skills. Each folder can be installed
on its own. To propose a fix, see [Contributing](CONTRIBUTING.md).

For the optional T3 dashboard, see the [coordinator handoff](docs/coordination.md).
Keep a separate profile and store in each environment.
The [optional T3 host kit](deploy/t3/README.md) pins all five skills and
launchers on a personal POSIX host. Use `./t3 preflight` during offline setup
and [`./t3 check-startup`](deploy/t3/README.md#before-and-after-a-restart)
once configured. Managed Linux containers can install individual skills
and run the [offline tests](tests/README.md) independently of the kit.

[WD Context](skills/wd-context/README.md) includes an optional [shared guidance index](skills/wd-context/references/global/README.md).
See [knowledge sharing](docs/context-sharing.md) for separate personal and team stores.

## Install

Requires Node.js/npm and Git. Installing from a private repository also requires
repository access and Git authentication.

Browse this release from the root of a clean checkout at the reviewed commit.
The default GitHub branch can contain a different set of skills.

```sh
npx skills@1.13.1 add "$PWD" --list
```

Check the list against the [catalog](#skills) below. To install all five in the
current user profile, run this from the same checkout. For a subset, replace
`'*'` with the approved skill names separated by spaces.

```sh
npx skills@1.13.1 add "$PWD" --skill '*' --agent cursor claude-code codex -g
```

The installation supplies skill files only. The [portfolio package](skills/wd-portfolio/README.md)
includes one TypeScript definition for three T3 workflows. Installing the skill
does not activate them, schedule jobs or copy any work records. Review the
server configuration separately. Keep maps, notes, feedback and credentials
in their own environment.

To install just the review skill for Cursor across projects, use the
same approved checkout.

```sh
npx skills@1.13.1 add "$PWD" --skill wd-pr-review --agent cursor -g
```

For Cursor, Claude Code and Codex together, include all three clients.

```sh
npx skills@1.13.1 add "$PWD" --skill wd-pr-review \
  --agent cursor claude-code codex -g
```

Omit `-g` to install into the current project. The
[skills CLI](https://github.com/vercel-labs/skills) manages the installation paths
and supports symlinks or copies. Choose the agents you use: `--agent '*'` targets
every supported agent, including ones you do not have installed.

For a local source, repeat the installation from the newly reviewed
checkout. For a skill installed from a remote source, use the update command.

```sh
npx skills@1.13.1 update wd-pr-review -g
```

Use `-p` instead of `-g` to update the current project's installation.

Git commits identify catalog versions. To pin or roll back, replace the placeholder
below with a full commit SHA. A full SHA stays fixed while branches and tags can move.

```sh
npx skills@1.13.1 add 'https://github.com/SoulEvill/wendao-skills#<full-commit-sha>' \
  --skill wd-pr-review --agent cursor -g
```

The selected commit must contain that skill name. For GitHub Enterprise or other Git
hosts, prefer a clone URL ending in `.git#<full-commit-sha>`. The CLI also recognizes
bare GitHub Enterprise URLs when their host is configured through `GH_HOST`; an
unrecognized bare HTTPS host may not parse `#ref` as a Git revision. See the
[CLI source parser](https://github.com/vercel-labs/skills/blob/7407f3893ad4dceab546ac002c3ef806e4000c73/src/source-parser.ts).

## Skills

Skill names use `wd-` (Wendao), for example `/wd-pr-review`.

| Skill | What it does |
| --- | --- |
| [wd-portfolio](skills/wd-portfolio/README.md) | Optional T3 coordinator for roadmaps, evidence, holds and delivery acknowledgments. |
| [wd-workspace](skills/wd-workspace/README.md) | Registers a portable map, checks routing and verifies local review evidence. |
| [wd-context](skills/wd-context/README.md) | Browse shared findings, select approved project guidance and pin a handoff across threads. |
| [wd-pr-review](skills/wd-pr-review/README.md) | Reviews PRs across nine axes with Standard or Deep investigation, scoped repository guidance, and a draft before publishing. |
| [wd-meta-skill-loop](skills/wd-meta-skill-loop/README.md) | Records requested feedback and keeps a version history of approved skill edits. |

## Add a skill

Use `skills/<name>/` or one optional group level, `skills/<group>/<name>/`.
Each skill needs `SKILL.md` and a human-facing `README.md`; groups have no `SKILL.md`.
Names must be unique across the catalog because installation is flat by name.
Keep required resources inside the skill folder and add one row to the catalog above.
See [CONTRIBUTING.md](CONTRIBUTING.md) for validation and packaging checks.

## Validation

The [test suite](tests/README.md) checks installation, context selection, local
skill history, synthetic review fixtures and portfolio behavior. These tests
do not call models or measure review quality. See
[validation status](docs/validation.md) for what was executed.

## Design and license

The collection follows the self-contained, composable approach used by
[Matt Pocock's skills](https://github.com/mattpocock/skills). The portable file format
comes from the
[Agent Skills specification](https://agentskills.io/specification).
The review rubric's sources are recorded in
[design references](skills/wd-pr-review/references/research.md).

[MIT](LICENSE).
