# Export one reviewed synthetic lesson

Use only public synthetic fixtures, POSIX, Python 3.9+ and uv. Run from the
installed skill directory in a trusted environment. Keep the files outside
Git in a private scratch directory. Use absolute physical paths without links.
No installation, network, Git operation or live check is needed.

## Review the fixture

Set `SOURCE` to a new Markdown file path. Save this example there using UTF-8,
LF endings and one final newline. Another authorized synthetic Markdown
source can be used if it supports every statement in the same template.

```text
# Synthetic parser report
Parser head B shares the tree of A. The earlier green hosted matrix and review cover A.
Only A has a test record. The report names B. Live installation is unknown.
The release owner holds delivery. The reviewer can only inspect the exact check record
for B read-only and report gaps locally.
```

Set `FIELDS` to a separate JSON path and save these exact fields once. Choose
current observation and expiry dates before review. Replace the placeholder
digest with the independently verified SHA-256 of the exact synthetic Markdown.

```json
{
  "synthetic": true,
  "id": "parser-evidence",
  "audience": "example-team",
  "document_name": "example-parser-report",
  "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "observed": "2027-01-01",
  "expires": "2027-02-01",
  "evidence": "parser-head-b",
  "owner": "release-owner",
  "decision": "hold",
  "next_step": "inspect-b-check-record"
}
```

Only the dates and digest may vary. The template describes a synthetic parser
release. A and B share a tree. The earlier green hosted matrix, test record
and review cover A. The report names head B. Whether B was tested or reviewed
remains unknown, as does the live installation. Delivery stays on hold for the
release owner. The reviewer's sole task is to inspect B's exact check record
read-only and report gaps locally. This example grants no real permissions.

## Export after approval

The exporter checks the template and digests. It emits fixed claims without
interpreting the Markdown. Even unrelated gardening notes could pass with
matching digests. Before approval, the reviewer must verify every claim
against the actual source, including the limits on the fictional reviewer's
authority. Reject unsupported claims, private data, paths or operational
receipts. For example, use
`shasum -a 256 "$SOURCE" "$FIELDS"` to inspect both hashes. Obtain explicit
owner approval of the fields digest and set `FIELDS_SHA256` to that approved
value. A changed source or fields file needs fresh review. The helper cannot
prove approval, synthetic origin or the truth of the example.

Set `PACKET` to a new file path. Use a private creation mask and protect
existing files from shell redirection.

```sh
(umask 077 && set -C && uv run --offline --no-project --no-python-downloads --script scripts/export_lesson.py "$SOURCE" --fields "$FIELDS" --reviewed-sha256 "$FIELDS_SHA256" > "$PACKET")
```

The helper reads single-link regular files up to 1 MiB for the source and
16 KiB for the fields. Only the source digest enters the packet from the
Markdown. The exporter emits v2 JSON on stdout. On failure stop and discard
any empty file created by the shell. On success follow [local intake](lesson.md)
for a separate review and approval of the **packet** digest before import.
