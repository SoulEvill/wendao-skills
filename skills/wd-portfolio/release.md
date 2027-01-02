# Compare a staged T3 release with its PR evidence

Use [release.py](release.py) for a five-skill T3 host kit release with a
squash merge and separate PR and manual checks. Run from a trusted copy of
this skill on POSIX with uv, Python 3.11+ and system Git. The example also
uses jq. Work as the host owner during exclusive maintenance. Protect the
host, catalog, Git metadata and their ancestors from other writers.

Obtain the repository, PR, reviewed head, merged squash commit and shared
root Git tree ID independently from the release owner. Verify the merge
record and catalog identity separately. Use full lowercase SHA-1 IDs and a
trusted primary catalog checkout with both commits available offline.
A base change that produces a different tree needs fresh review.

## Compare once

Choose the exact workflow paths, events and job names from the approved
requirements before collecting evidence. Save one [checks.py result](checks.md)
per workflow and event at the reviewed PR head. Keep nonpassing reports too.
Use the same required jobs in both commands. Repeat only `--expect`.
This example uses the two sets of jobs in that guide. Replace the synthetic
values and paths.

```sh
workflow=.github/workflows/ci.yml
jq -s '.' pr.json manual.json |
  uv run --offline release.py --root /srv/example --catalog /srv/example/catalog \
    --repo example/project --pr 7 \
    --head aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa \
    --squash bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb \
    --tree cccccccccccccccccccccccccccccccccccccccc \
    --expect pull_request "$workflow" package \
    --expect workflow_dispatch "$workflow" package \
    --expect workflow_dispatch "$workflow" 'native (macos-latest, 3.11)' \
    --expect workflow_dispatch "$workflow" 'native (macos-latest, 3.14)' \
    --expect workflow_dispatch "$workflow" 'native (windows-latest, 3.11)' \
    --expect workflow_dispatch "$workflow" 'native (windows-latest, 3.14)'
```

For missing evidence, supply only the available reports, for example
`jq -s '.' pr.json`, or pass `[]` on stdin. Keep all expectations. A push
can be checked additionally with its own `--expect push` entries. A successful
PR rollup cannot fill a missing manual run. A skipped native job gives no
native coverage. A historic PR run with a lost association stays a gap even
if another event passed on the same commit.

## Interpret the local JSON

- `head_tree` and `squash_tree` compare each commit's full tree with the
  approved tree. The catalog's index and working files are ignored.
- `host.pin` checks the regular owner file `toolkit.commit` for the squash
  ID with an optional final LF. `host.active` checks the literal relative
  symlink target at `.local/home/.wendao-skills/active`. `host.stage` checks
  the named squash directory beside it against committed skills and kit
  files, including exact names, bytes and read-only modes. A matching stage
  alone can be inactive. Investigate every mismatch or unverified field.
- `ci` lists the expected jobs and observations separately. Only the
  independently required jobs count. Verify provenance and freshness of
  saved reports separately. Never replace missing evidence with a label.

Exit 0 means every comparison matched. Exit 1 reports gaps or drift. Exit 2
indicates invalid arguments or inconsistent input. Limits are 2 MiB of
stdin, 2 MiB of Git listing, 32 path components, 64 MiB of staged files and
10 seconds per Git call. The helper runs only system Git. It never launches
host code, changes installation state or contacts a service. Client links,
runtime, discovery, routing, server behavior and release authority remain
separate operator checks.
