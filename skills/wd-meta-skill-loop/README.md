# WD Meta Skill Loop

Record feedback when you ask, review a proposed improvement and keep a local
history of the versions you approve.

## Install

Run this from the root of the reviewed catalog checkout.

```sh
npx skills@1.13.1 add "$PWD" --skill wd-meta-skill-loop --agent cursor claude-code codex -g
```

Install independently of the other catalog skills. The bundled script needs
Bash 3.2+ and Git. Node.js and npm support the skills CLI and upstream tracking.
Use the default linked installation so the tools work on the same files.

## Use

- “Log feedback on wd-pr-review. The summary buried the blocking issue.”
- “Show open feedback for wd-pr-review.”
- “Propose a refinement and wait for my approval.”
- “What changed in v2?” or “Undo that change.”

Only explicitly requested feedback is recorded. Starting with msl 0.4.0,
the default keeps only the entry, even when Claude provides a session ID.
Use `--session none` for the same behavior on older versions. Only with
explicit authorization and permitted retention, use `--session current`
for the active Claude Code conversation or `--session FILE` for a specific
file. Both copy the entire file. Keep `~/.meta-skill-loop/`
private. Its contents can include conversation copies. Use separate homes
for unrelated personal and work accounts. Review the exact text before
sending anything upstream. Avoid logging private data on a shared host.

Use one version of the tool and a private local workspace per execution
identity. Keep the workspace on a filesystem that supports exclusive file
creation and hard links. Feedback IDs have small, empty reservation files in
`feedback-ids/`. An interrupted write can leave a gap. Keep the reservations
with the workspace. If a lock times out, confirm all writers have stopped
before an operator investigates. Do not share a live workspace across hosts.

If a feedback update fails during `keep`, `update --apply` or undo, the version
may already exist. Check `msl history <name>` and `msl feedback list <name> --all`.
After resolving the write error, repair each affected entry with
`msl feedback mark <fb-id> applied --fixed-in vN` for a confirmed fix or
`msl feedback mark <fb-id> open` for a confirmed undo.

## Installer-managed releases

An agent can sign in under one `HOME` and discover skills in another.
Use the operator-approved discovery profile for each msl command only.
For the T3 kit, with `ROOT` set to the approved host root, run

```sh
profile="$ROOT/.local/home"
HOME="$profile" bash "$profile/.agents/skills/wd-meta-skill-loop/scripts/msl" init
HOME="$profile" "$profile/.meta-skill-loop/bin/msl" add wd-context
HOME="$profile" "$profile/.meta-skill-loop/bin/msl" status wd-context
```

Use explicit profile paths because the calling shell expands `~` and `$HOME`
before it applies the override. Leave the provider's login, environment and
credentials unchanged. Keep any `MSL_HOME` override private to that profile.

After every kit release change, repeat `init` from the active installed
script above before using the launcher. Existing registrations persist.
Kit feedback requires msl 0.5.0 or later. **During a legacy rollback, do
not run the old script, including init, or record feedback.** Resume after
the installer restores a supported release and you repeat initialization.

Register by name as above or pass `"$profile/.agents/skills/wd-context"` to
`add`. The installer owns client links and release changes. Each feedback
entry records the commit, release path and content fingerprint **at capture
time**. If the behavior occurred earlier, describe that separately in the
entry. Use `msl feedback list wd-context --all` for history. Status and capture
check links and compare content with the first local observation of each
commit. Status lists healthy registrations alongside errors and exits nonzero
on drift. The installer verifies original contents and handles drift. Archive
an old editable registration with `msl remove wd-context` before adding it again.

Once you verify a fix in a deployed release, close the feedback with
`msl feedback mark <id> applied`. Omit `--fixed-in` because only editable
skills have local version tags. This updates the private record and keeps
the original capture details.

## Checking and taking updates

For a managed `skills-cli` skill, run `bash scripts/msl update <name> --check`
from this skill's directory. This checks only local files, the skills CLI lock
file (`~/.agents/.skill-lock.json`) and recorded history. It cannot tell you
whether the publisher has a newer release. If an installer already replaced the
skill, msl records the installed revision in `~/.meta-skill-loop/` and restores
your saved version in the live folder shared by linked tools. It can also save
uncommitted edits before stopping. It never runs the installer or applies a new
version during a check.

An installer can exit successfully without finding an installation. If the live
content is unchanged, msl cannot verify remote freshness. It stops before
applying any older pending update. Inspect the local diff and lock file before
choosing whether to take a recorded version.

With approval, use `bash scripts/msl update <name> --no-fetch` to take an
already installed or recorded update offline. This applies it directly if you
have no refinements, or prepares a merge for review. Without `--no-fetch`,
an update or `--take-upstream` on a clean skill runs
`npx -y skills@1.13.1 update <name> -g -y`. This can access the network and
change the global skill, links and lock file. A CLI failure stops msl with a
nonzero exit. Inspect those files for partial changes before retrying.

## Moving from the standalone skill

This package carries the [standalone implementation](https://github.com/SoulEvill/meta-skill-loop/tree/1b5f7869130e387b1cc0f400e44e57b454be02f8)
and keeps its existing data format. In the same profile, ask the new skill to
initialize its launcher and show status. Check your existing feedback and
versions before retiring an old installation. Initialization keeps the data
directory in place. It does not import history from another host or rename
managed skills. Avoid using two launchers against one profile.

For diagnostics run `bash scripts/msl --help` from this skill's directory.
Run `bash scripts/msl init` there to rebind the launcher after an installation
change. Do not delete your feedback directory during an upgrade.
