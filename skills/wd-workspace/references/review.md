# Verify before delivery

The trusted coordinator freezes the project, full product base and head commit
IDs, knowledge commit, map fingerprint and optional session from approved state.
Take no expected values from the submitted packet. Run the installed workspace
script from outside the proposed change.

## Local Git without a session

When the coordinator has both checkouts and needs no session receipt, run
this once from the trusted skill directory. Supply `--workspace MAP` if needed.

```sh
python3 -IB scripts/workspace.py review --from-git --repo ROOT --project ID \
  --base BASE --head HEAD --revision KNOWLEDGE --expect-map SHA256
```

The coordinator derives all changed paths from the frozen comparison and reads
only routed shared documents from regular Git blobs at the knowledge commit.
The documents must be UTF-8 text without NUL bytes and fit within 32 KiB total.
This mode ignores stdin, reads no task notes and creates no receipt. It rejects
`--session` and `--paths-only`. The default output is proof metadata only.
Add `--emit` to include the verified evidence for an approved recipient.

## Reader packet or named session

1. Call `review --repo ROOT --project ID --base BASE --head HEAD --revision KNOWLEDGE --expect-map SHA256 --paths-only` and supply `--workspace MAP` if needed.
   It derives the unique merge base and the complete local path list. Renames
   include both sides. An empty, ambiguous or partly unmatched comparison stops.
2. Run the trusted reader with the same checkout and map. Supply `--json --expect-map SHA256`,
   the named session if applicable and each path as a distinct `--changed=PATH`
   argument. When unpinned, pass the frozen knowledge ID as `--revision`.
   Never include task, resume, or start. Pass the raw result through a private
   pipe to the coordinator, outside the independent reviewer's conversation.
3. Run the same review command without `--paths-only`. Include `--session NAME`
   when a session is expected. Supply the reader JSON on stdin. The default
   output contains proof metadata only. Add `--emit` only to forward the
   verified evidence to an approved recipient. Stop on either process failing.
   A new head or map requires a new comparison. Never forward a rejected packet.

Both tools must support the pinned review envelope. This adds the complete
sorted, deduplicated `changed` list to reader JSON. An older packet without that
field fails verification. Refresh both tools together and regenerate the packet.
Use a full product clone and commit IDs in each repository's own object format.
The offline check compares every path, the map, selected document order and reasons,
source, project, role, revision, session label and local committed blob bytes.
It cannot certify the truth of approved prose or the model's reasoning. A valid
receipt is resolved separately by the reader. A host must enforce the gate and
restrict reviewer filesystem access when confidentiality matters. Running a
reader and a verifier in a single model transcript cannot hide earlier inputs.
Remote-only sources require an approved local snapshot for this proof.
