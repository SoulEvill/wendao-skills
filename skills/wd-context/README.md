# WD Context

Ask “What conventions apply to the files I changed?” or “Pick up the checkout
handoff.” The agent loads the matching guidance, reports missing coverage and
cites the knowledge commit. Ask it to pin a session when several threads need
the same evidence. An independent review can use that snapshot without the
author's working note.

## Two sources

| Question | Source |
| --- | --- |
| What ships with this version? | The [shared index](references/global/README.md) and the requested public topic. No repository login or workspace is needed. |
| What did this team or project accept? | The registered Git knowledge source for this environment at the selected revision. |
| What changed upstream? | Compare reviewed toolkit revisions. Adoption is a separate local decision. |

The installed catalog is a snapshot. Updating it never changes an approved project
brief. Ask explicitly to compare published findings and local guidance. Keep
private notes in the registered repository and working plans out of ordinary reviews.

## Private lessons

Use `scripts/lesson.py review` to inspect a [packet](scripts/lesson.md) locally.
Version 1 cites a Git revision. Version 2 cites Markdown by digest. The
[exporter](scripts/export_lesson.md) checks a fixed synthetic template and
the input digests. A reviewer must verify every claim against the actual
synthetic source. All permissions in the example are fictional.

Check [owner decisions](scripts/govern.md) for adoption, replacement or
retirement without applying them. Confirm the audience and destination and
import only the exact packet the owner approved. Keep the receipt for
[readback on each host or mount](scripts/readback.md) and rollback.
Import leaves Git and the registered routes unchanged.

## Install

Run this from the root of the reviewed catalog checkout.

```sh
npx skills@1.13.1 add "$PWD" --skill wd-context --agent cursor claude-code codex -g
```

Install once per trusted execution environment. Remove `-g` for a project install.
The reader uses Python 3.9+ and Git. It has no Python package dependencies.
The optional GitHub adapter requires an authenticated `gh` on the host.
Keep one installation per profile. Retire any pilot installation at cutover.

For managed POSIX hosts the operator can put `workspace.store.json.sha256`
beside the primary `store/` checkout. A dedicated private Git repository
may be the immediate parent. The owner may version the trusted map JSON
there. The pin must always remain untracked. The reader
rejects pins in its index or HEAD, linked parents and enclosing checkouts.
The operator must verify the parent's privacy and purpose. Use a single
regular file without links, owned by the reader, mode 0400 or 0600. Supply
the independently approved map digest as 64 lowercase hex digits with an
optional LF. Protect this location. Only an absent file skips this check.
Neither a different home nor a map override changes where the reader looks.
Any `CONTEXT_EXPECT_MAP`, `--expect-map SHA256` and session must agree.
The flag or environment variable also requests `changed`, the canonical
set of requested paths. The file alone preserves ordinary v1 output.

A read-only map parent can use `CONTEXT_SESSION_DIR` pointing
to a pre-created, private absolute directory outside the product and knowledge
repositories (mode 0700 on POSIX). Keep the map location fixed between reads.
The host must protect these settings and the map. A reader cannot grant or
enforce filesystem access.

## Register a checkout

Keep three siblings in a trusted directory. Put the application in `store/`,
a separate Git checkout with committed notes in `knowledge/`, and this operator
configuration in `workspace.json`. Replace the sample names and create the
referenced files before reading. Omit the task mapping if no plan is needed.

```json
{
  "version": 1,
  "project": "example/store",
  "checkout": "store",
  "source": {"git": "knowledge", "ref": "refs/heads/main"},
  "areas": {
    "project": {"on": ["README.md"], "docs": ["packs/terms.md"]},
    "checkout": {
      "on": ["checkout/", "tests/checkout/"],
      "docs": ["packs/terms.md", "packs/checkout/rules.md"]
    }
  },
  "tasks": {"continue": "work/checkout/plan.md"}
}
```

When products share a trusted parent, use `workspace.store.json` for `store/`.
Linked worktrees use the primary checkout's directory name. The reader uses
`workspace.json` only if the named entry is absent. A broken link or invalid
map stops the read. An explicit `--workspace` takes priority over
`CONTEXT_WORKSPACE`, and either overrides automatic selection. Resolve local
paths relative to the map. Keep credentials and private content out of the skill.
Use separate identities and repositories for different audiences. Selection
controls what goes into the brief. Filesystem and repository permissions
control who can read the underlying notes.

A plain read uses the `project` area. Changed paths select the union of matching
areas. A trailing slash matches descendants. Put shared rules in every area
that needs them. Unmatched paths return a gap. The tool reads committed content
only and never pulls from a remote automatically. Keep stable guidance in
`packs/` and short-lived assignments in `work/`. Use Git review to update shared
rules. Reuse a stable task by committing the next note and starting a new
named session before the next update. Always resume a task slot with its
assigned session name. Retire unused bindings at a map change.

## Try a handoff

1. Ask “Pin the current handoff as checkout-17 and summarize the plan.”
2. In a fresh thread ask “Review the change to checkout/cart.py using checkout-17 shared guidance.” Supply the actual diff or commit separately.
3. Check that both cite the same knowledge revision and only the first includes the plan.

By default the host stores a small receipt in `.local/sessions/` beside the map.
It pins the map fingerprint and knowledge commit. Start a new session when
switching maps. To replay an old pin, select the unchanged original map by
its original path with the same session storage. Never rewrite receipts.
A session does not copy a conversation or freeze the application code.

For a diagnostic from the product checkout, set `SKILL` to the installed skill
directory and run the following commands. The agent normally handles these.

```sh
uv run --offline --no-project --no-python-downloads --script "$SKILL/scripts/brief.py" --help
python3 -I -B "$SKILL/scripts/brief.py" --changed checkout/cart.py --preview
python3 -I -B "$SKILL/scripts/brief.py" --changed checkout/cart.py --check
```

Preview explains the routing without opening the knowledge source. Check reads
the documents and hides their bodies. Neither measures whether a reviewer follows
the guidance. A stale worktree registration fails even if a new checkout reuses
the path. Provision a fresh binding when replacing a primary checkout.
