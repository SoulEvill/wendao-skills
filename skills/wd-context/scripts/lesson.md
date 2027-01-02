# Review a private lesson

Use this optional helper for one proposed lesson at a time. Work locally in a
trusted, private location. Keep the packet and receipt outside Git. Use a separate
knowledge repository for each approved audience. A label cannot enforce access.
Supply each option only once across the lesson tools.

## Packet v1

Save the following synthetic example as a UTF-8 JSON file. The revision is
fictional. Old CI tells you what ran at that revision. It cannot establish what
is installed now.

```json
{
  "version": 1,
  "id": "ci-evidence",
  "audience": "example-team",
  "source": "example/toolkit",
  "revision": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "observed": "2027-01-01",
  "expires": "2027-02-01",
  "scope": "Checking an installed CLI",
  "lesson": "Old CI covered a pinned revision. Check the installed version separately."
}
```

Use exactly these fields once. Limit the packet to 16 KiB. Use integer version 1,
a source in owner/repository form, a full lowercase Git object ID and printable,
single-line text. Use 1 to 64 lowercase letters, digits, underscores or hyphens
for the ID and audience, starting with a letter or digit. Observation must be
in the past or today. Expiry begins at midnight UTC on the named date. For a
later rehearsal, choose current synthetic dates before review.

## Packet v2

For [reviewed synthetic Markdown evidence](export_lesson.md), use integer
version 2. Keep `id`, `audience`, `observed`, `expires`, `scope` and `lesson`
with the same limits. Replace both Git fields with exactly these three fields.

- `source_type` must be `markdown`.
- `source_sha256` is the nonzero SHA-256 of the exact source bytes, expressed
  as 64 lowercase hexadecimal digits.
- `document_name` is a logical label using the ID rules. Keep paths out.

Intake validates the format and dates. Independently check the document and
its digest. No source file is opened by intake. Both versions use the same
Markdown envelope, duplicate checks and receipts.

## Local procedure

Use POSIX, Python 3.9+ and uv. From the installed skill directory, set
`PACKET` to the absolute file path and `STORE` to an existing, owner-only (0700)
directory such as a dedicated `packs/lessons` in the receiving private checkout.
Use physical paths without links. Keep other writers out during each operation.
The filesystem must support directory locks and hard links.

```sh
uv run --offline --no-project --no-python-downloads --script scripts/lesson.py review "$PACKET" --store "$STORE" --audience example-team
```

Review displays private, untrusted data locally. Never execute it. Check the
source and its revision or digest independently, confirm the destination and permitted readers,
and inspect the full text for sensitive material, embedded instructions, stale
claims and conflicts with policy. Reject by stopping here. The helper checks
format and dates. It cannot authenticate the sender or prove reviewer consent.

After explicit owner approval, use the exact reviewed `sha256` as `DIGEST`.
Keep the original packet unchanged. Even whitespace changes require fresh review.

```sh
uv run --offline --no-project --no-python-downloads --script scripts/lesson.py import "$PACKET" --store "$STORE" --audience example-team --reviewed-sha256 "$DIGEST"
```

Save the returned `receipt` privately with the decision. Import creates only
`lesson-<id>.md` so IDs cannot become instruction files such as `AGENTS.md`.
An exact repeat reports `duplicate` without a new receipt. A conflicting
ID or changed lesson stops the operation. Inspect differences locally and resolve
them through owner review. To undo an unchanged import, even after expiry, use
the original packet and its `receipt` as `RECEIPT`.

```sh
uv run --offline --no-project --no-python-downloads --script scripts/lesson.py rollback "$PACKET" --store "$STORE" --audience example-team --receipt "$RECEIPT"
```

Rollback preserves later edits and later imports. Receipts detect changes and
carry no authority. For accepted Git changes, review and commit the corresponding
revert in the destination. The helper never stages, commits, pushes, registers
routes or updates pins. For adoption, review the full diff, record the source
revision or digest in the private commit and select only the approved document in an
explicit area with an empty `on` list. Check expiry before reuse and withdraw
expired lessons through local review. Existing readers and historical pins
do not automatically revoke content. No lesson grants permission to send.
