# Verify an imported lesson

Use POSIX, Python 3.9+ and uv from the installed wd-context directory. Keep
`lesson.py` alongside `readback.py`. Use the `receipt` saved from the
[reviewed import](lesson.md) as `RECEIPT`. It covers every byte of the Markdown,
including the random import ID. The packet's `sha256` covers different bytes.
Never derive the expected value from the destination under test.

Confirm the approved audience and the physical root independently. The only
supported location below that root is `packs/lessons/lesson-<id>.md`. Keep
other writers out during the check. With the synthetic ID and audience from
the import example, run this on the host with its absolute knowledge root.

```sh
uv run --offline --no-project --no-python-downloads --script scripts/readback.py --root "$HOST_ROOT" --id ci-evidence --audience example-team --receipt "$RECEIPT"
```

In the receiving environment, repeat with the same trusted receipt and the
absolute root visible there. A read-only mount works. No packet is required.

```sh
uv run --offline --no-project --no-python-downloads --script scripts/readback.py --root "$MOUNT_ROOT" --id ci-evidence --audience example-team --receipt "$RECEIPT"
```

Success returns only `status` equal to `verified` and the file `receipt`.
The reader checks the imported v1 or v2 fields, ID, audience and current UTC
date window. Links, missing files, files over 32 KiB, edits and later imports
fail closed. On error, stop and review the path and original decision locally.
Matching bytes cannot prove mount identity, access controls or permission to share.
