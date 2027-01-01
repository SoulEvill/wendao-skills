# Share guidance without sharing a host

A workspace binds a checkout to one Git knowledge source. Keep the same protocol on
each host. Each owner controls the origin, access and accepted revision. Use separate
repositories when readers differ. A folder, a worktree or a filtered prompt cannot
enforce read permissions.

| Audience | Storage | Update |
| --- | --- | --- |
| Anyone | WD Context's [support topic](../skills/wd-context/references/global/support.md) | Review a public change, then accept a specific commit locally |
| Personal | One private repository for approved durable personal packs | Owner reviews changes and pushes to the private origin |
| Team | One internal repository per permitted audience | Team reviews internal changes using its own access controls |
| One assignment | Local working note or an approved team-only working area | Remove its binding after closure |
| One T3 server | T3 Workflow Store | Keep tasks and receipts on that server |

## First migration

1. Inventory the currently selected packs. Review each document, including project names,
   URLs and author metadata, against the intended audience. Start a fresh, empty **private**
   remote and a clean working directory once the owner approves. Copy only those reviewed
   Markdown files under `packs/`. Leave old history, `work/`, profile files, credentials,
   assignments, logs and the source `.git` directory behind.
2. Review the complete staged diff and commit a clean root. Push only that branch. Confirm
   repository visibility and access before uploading. Verify a fresh clone using
   `git ls-files`, `git log --oneline` and the actual reader. Keep the old checkout
   offline for historical pins. A new root cannot replay old commits.
3. Clone the approved remote adjacent to the product checkout. Set the trusted map's
   source to `{"git":"knowledge","ref":"refs/heads/main"}` for a clone named `knowledge`.
   Remove private task bindings from shared maps. Keep machine-specific paths, credentials
   and registration outside product code. Verify routes and content before switching.
4. For updates, review the incoming diff, fast-forward the approved clone, and start a
   fresh session. The reader never pulls implicitly. Ordinary reviews replay a pinned revision.
   A live named-area read rejects a pin behind the approved local ref. Refresh the clone
   from an approved source before policy-sensitive work. Offline checks cannot observe
   remote revocations. No cached or current text confers permission to send. After a map change, review and re-pin. Roll back a
   bad update by reverting the accepted change in the destination repository.

## Optional upstream recommendations

Follow the [shared index](../skills/wd-context/references/global/README.md) in an approved checkout.
For a project that wants recommendations, review the published topic at a specific commit.
Copy `skills/wd-context/references/global/upstream-skills.md` from the toolkit
to `packs/global/upstream-skills.md` in the receiving knowledge repository. Record the source commit in the receiving review.
Register this entry inside `areas` and use `brief.py --area recommendations`.
Skip this entry entirely on other projects. No support reply or installation is implied.

```json
{
  "recommendations": {
    "on": [],
    "docs": ["packs/global/upstream-skills.md"]
  }
}
```

## Optional shared support area

Use the reviewed toolkit checkout or an approved mirror. Inspect
`git -C "$TOOLKIT" show "$PIN:skills/wd-context/references/global/support.md"` at the full approved commit.
Import only that text as `packs/global/support.md` in the destination through normal
review. Record the toolkit commit in the import commit message. Keep a separate
`packs/policy/support.md` with the receiving owner's rules. Commit both files. Add
this entry inside the trusted workspace's `areas` only for participating projects.

```json
{
  "support": {
    "on": [],
    "docs": ["packs/policy/support.md", "packs/global/support.md"]
  }
}
```

Ask the agent for the support rules. The installed reader uses `brief.py --area support`
from the registered checkout. Verify that both documents are present in that order,
that ordinary reviews omit them, and that a missing policy fails the read. This is
explicit selection, not an enforcement mechanism. A human or the approved platform
must enforce outbound controls. When rules conflict or approval is unknown, keep
the result local. No posting, linking of accounts, automatic mirroring or merging
of private histories is needed. See the [communication assessment](communication-check.md).

Run `python -IB -m unittest discover -s tests/package -p test_shared_context.py`
from the toolkit root to rehearse two independent Git remotes, clone, update, pinned
replay, rollback and withdrawal locally. No network, accounts or T3 server are required.
