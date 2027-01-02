---
name: wd-meta-skill-loop
description: Feedback and version history for agent skills. Use when the user asks to log or record feedback on a skill ("log feedback on pr-review", "feedback on grill-me", "record this for the skill"), to refine or improve a skill from its feedback, to see their skills' status or open feedback, to see a skill's versions or what changed, to undo a change or go back to a version, to keep or discard edits to a skill, to update a skill from upstream, to send a skill change upstream as an issue or pull request, to add or stop managing skills, or says "wd-meta-skill-loop", "meta-skill-loop" or "msl". Log feedback only when the user explicitly asks to; don't suggest logging feedback otherwise.
---

# WD Meta Skill Loop

Record feedback only when requested. Change a skill only after the user approves
the proposed edit. Keep private history and conversation copies in the current
profile's `~/.meta-skill-loop/`. Never include them in a shared skill.

If the agent signs in under a different `HOME`, use the approved skill
discovery profile for msl only. For the T3 kit, set `profile="$ROOT/.local/home"`
from the approved host root. Prefix initialization with `HOME="$profile"`
and run each later command as `HOME="$profile" "$profile/.meta-skill-loop/bin/msl" …`.
Use explicit profile paths throughout. Leave the provider login and credentials
unchanged. See [the profile example](README.md#installer-managed-releases).

Use the `scripts/msl` bundled with this installed skill. Resolve its path relative
to this SKILL.md. Run `bash "<skill-directory>/scripts/msl" init` on first use in
a session. Initialization preserves the existing workspace and points the launcher
at this release, including after a move from the standalone package. If the host
blocks initialization, explain the requested access and stop.

In the instructions below, `msl` means `~/.meta-skill-loop/bin/msl`. Run the
commands for the user. Keep approval prompts enabled.

**Installer releases are feedback-only.** After each kit release change, run
`init` from the active installed script again. During rollback to a legacy
release before msl 0.5.0, stop. Do not run the old script or log feedback.
Register by name or installed path. For a
`feedback-only` row, use `msl feedback list <name> --all` for history.
After confirming a deployed fix, close the requested item with
`msl feedback mark <id> applied` without `--fixed-in`.
Never edit, link, refine or update these installations. Leave release changes
and link repairs to the installer. The version workflow below applies to
editable skills.

**Versions work like git.** Changes in a skill folder are *live edits* until `msl keep` makes them the next version (v2, v3, …). `msl discard` throws them away; they're saved, and `msl restore` brings them back. A skill installed with the `skills` CLI also tracks the published *upstream* versions, and updates are merged into the user's version instead of overwriting it. Each skill has one real folder; other tool folders link to it, so an edit reaches every tool.

## Log feedback: "log feedback on pr-review: …", "feedback on grill-me: …", "record this for the skill"

Read `references/feedback.md` in this skill's folder (usually `~/.agents/skills/wd-meta-skill-loop/references/feedback.md`) and follow it. Only when the user asks: log feedback only when the user explicitly requests it.

## Refine: "refine pr-review", "improve grill-me from its feedback"

Read `references/refine.md` in this skill's folder (usually `~/.agents/skills/wd-meta-skill-loop/references/refine.md`) and follow it.

## Send upstream: "send this upstream", "open an issue for pr-review's author", "make a PR with my change"

Read `references/contribute.md` in this skill's folder (usually `~/.agents/skills/wd-meta-skill-loop/references/contribute.md`) and follow it.

## Status: "meta-skill-loop", "status", "which skills have feedback?"

Run `msl status` and summarize it in a few lines: each skill's version (`v3*` means v3 plus live edits), open feedback, and state.
- Every note under the table names the command that deals with it. Offer that command, and run it only when the user agrees.
- Suggest "refine <skill>" when an editable skill has 2+ open entries.
- If unmanaged skills are listed, offer to add them, once per conversation.
- **Live edits** (`changed`): show `msl diff <name>`, then ask whether to keep or discard them. Before keeping, check `msl feedback list <name>`. If the edits address open entries, confirm with the user and add `--fixes fb-…,fb-…`.

## Add: "add my skills", "manage grill-me"

1. Run `msl add` with no name. It lists installed skills; `new` means not managed yet.
2. Confirm which to add. Suggest the ones the user actually uses, not every skill on disk.
3. Run `msl add <name>` for each (or `msl add <path>` for a specific folder). The skill is not modified. The kind is `feedback-only`, `skills-cli` (with upstream updates) or `local` (including skills in a Git repo).
4. If msl says the skill is also a separate copy in another tool's folder, ask whether to link it so one edit reaches every tool: `msl link <name>`. The copy is set aside in `~/.meta-skill-loop/archive/`, not deleted.

## Versions: "show versions of pr-review", "what changed?", "compare v2 and v4"

- `msl history <name>` lists versions with their date, what changed, the feedback each one fixed, and how much feedback was logged against each. A version that attracts new complaints is a likely regression.
- To compare:
  - `msl diff <name> v2 v4` compares two versions;
  - `msl diff <name> v2` compares v2 with the live folder;
  - `msl diff <name>` shows the live edits;
  - `msl diff <name> --upstream` shows the user's refinements compared with upstream.

## Go back: "pr-review got worse", "undo v4", "go back to v2"

Run `msl history <name>` and confirm with the user which version. Then:
- **Undo one change:** `msl revert <name> v4`. Everything else stays, including later upstream updates. Prefer this when the user blames one change.
- **Go back to a version:** `msl rollback <name> v2`. If it says this also brings back older upstream text, tell the user, and only rerun with `--yes` if they agree.

Either way the result is a new version, and the feedback the undone versions fixed is reopened. If the user asks to record why the change was worse, log it as feedback on that version (Log feedback, with `--version v4`), so the next refine knows what to avoid.

## Updates: "is there an update for grilling?", "update grilling", or an upstream note in status

**Just checking** with `msl update <name> --check` is local only. It never runs the installer or checks the publisher. If an installer already replaced the live folder, msl records that upstream in local history and restores the user's saved version in the folder. Summarize any pending diff and ask whether to take it. A clean result says only that no local update is pending.

**Taking an approved update** applies only to `skills-cli` skills. If the update is already installed or recorded, run `msl update <name> --no-fetch`. Use `msl update <name>` only when the user authorizes a global update. On a clean skill this runs `npx -y skills@1.13.1 update <name> -g -y`, which can change live files, links and the installer lock file. If it fails, report the error and inspect for partial changes before retrying.
- **No refinements:** the update is applied directly as the next version. Report it.
- **Refinements:** msl prepares a merge for review with the user's saved version live. Show `msl diff <name> --merge`, which is what the skill would become.
- **Conflicts listed:** edit the files in `~/.meta-skill-loop/skills/<name>/merge/` to resolve each `<<<<<<<`/`>>>>>>>` section by intent (`msl history <name>` and the feedback say why each refinement exists). Show the result.

Then wait for the user's decision:
- **Approve:** `msl update <name> --apply -m "<summary>"`. Add `--fixes fb-…` for feedback that the new upstream fixes.
- **Not now:** `msl update <name> --abort`. Their version stays live.
- **Take the recorded upstream as published, dropping the refinements:** `msl update <name> --take-upstream --no-fetch`. The refinements stay in history.

## Stop managing: "remove grill-me from meta-skill-loop"

`msl remove <name>` archives its versions and feedback. The skill itself is untouched.

## Rules

- Never edit a skill without the user's approval. Never move, delete, or rename a skill folder.
- Don't search the disk for skills: `msl add` lists them, and `msl path <name>` gives a managed skill's folder.
- Never edit files in `~/.meta-skill-loop/` by hand. Use `msl`. The one exception is resolving a pending merge in `…/merge/`.
- `~/.meta-skill-loop` holds private work: feedback and copies of conversations. Never copy it anywhere public.
- If the host blocks writes, explain which local operation needs permission and wait.
