# Check the independent review queue

Run [reviews.py](reviews.py) from this skill folder with uv and Python 3.11+
(standard library only). It reads a private snapshot on stdin and prints one
JSON queue in the requested reviewer order. It never contacts a service,
dispatches work, updates records, grants approval or authorizes a merge.

Freeze one repository, target base tip and candidate head independently of
review reports. Include every writer, including anyone who made a fix, with
repeated `--author` flags. Repeat `--reviewer` for each required independent
reviewer. Use stable principal IDs in one namespace. Resolve aliases and
verify ownership first. A new thread or attempt alone cannot establish a new
identity. Stop if independence, coverage or the current comparison is uncertain.

## Example

This synthetic queue has one recorded review.

```sh
uv run --offline reviews.py --help
uv run --offline reviews.py --repo example/project --author writer --reviewer reader \
  --base aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa \
  --head bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb <<'JSON'
{"total_count":1,"reviews":[
  {"repo":"example/project","base":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","head":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","reviewer":"reader","attempt":1,"status":"reviewed"}
]}
JSON
```

Change only `--head` to `cccccccccccccccccccccccccccccccccccccccc` after a
fix. The old review becomes `stale` and the command exits 1. Preserve the
original record. Collect a fresh independent review on the new comparison
and add it as attempt 2, updating `total_count` to 2. Never relabel an old
review with the new commits. Refresh after a base change too.

## Snapshot contract

- Use the exact fields above. Supply one UTF-8 object up to 256 KiB with
  a complete count of 0 to 512 attempts for this work item and roster.
  Repository IDs match exactly. Both pins must be distinct, nonzero, full
  lowercase Git IDs of the same length (40 or 64 hex digits).
- Use 1 to 64 distinct IDs per role. IDs start with an ASCII letter or
  digit and may also contain `.`, `_`, `:` or `-` up to 96 characters total.
  Matching ignores ASCII case. The two roles must be disjoint.
- Record one current status per attempt. Number attempts consecutively
  per reviewer across fixes and retries, starting at 1. Use `pending`,
  `failed`, `cancelled`, `changes_requested` or `reviewed`. Reserve `reviewed`
  for a completed review with no outstanding changes requested. A finished
  agent run alone supplies no such evidence.

Only the greatest attempt number per reviewer counts. A missing attempt
history gives `missing`. A different comparison gives `stale` with its
observed pins and status. A failed or unfinished retry supersedes any
earlier result. Exit 0 means every reviewer has a current `reviewed` record.
Exit 1 means gaps or outstanding work. Exit 2 means invalid or conflicting
input. Reconcile the source before retrying.

The helper cannot authenticate a snapshot, detect omitted attempts, verify
the diff or assess review quality. Keep reviewer inputs separate from author
notes. Verify the comparison and evidence independently on the trusted host.
