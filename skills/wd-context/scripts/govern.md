# Check a private lesson decision

Run this optional check manually from the skill directory with POSIX, Python
3.9+ and uv. It reads local files only. Keep the original packets and separate
decision evidence private, outside Git. Use physical absolute paths to regular
files without links, each at most 16 KiB. Keep other writers out during review.

1. Follow [lesson review](lesson.md) for each proposal. For a replacement,
   review the proposed packet in a separate empty private store to avoid an ID
   conflict. Check the destination, source, audience and exact content with
   the owner. For an existing lesson, independently verify the active version
   against the destination and saved import evidence. Use its original JSON
   packet as `CURRENT`. Stop on local edits or uncertain state.
2. Write one UTF-8 JSON decision using the applicable fields below. Use the
   exact `sha256` from packet review, including original whitespace. Keep
   decision fields out of the lesson. Decision version 1 is independent of
   packet format. The installed [lesson.py](lesson.py) validates packet versions.
3. Have the owner review the action, packet digests and deadline. Obtain the
   approved SHA-256 of the **decision file bytes** through a trusted channel
   as `PIN`. Never derive approval from the incoming files. A label and digest
   cannot authenticate the owner or prove consent.

## Example decision

This synthetic example uses placeholder digests. Replace both and choose a
future deadline before review. Use exactly the fields shown, once each, with
integer version 1 and lowercase hexadecimal SHA-256 values. Use the same label
syntax for the owner as for the packet audience.

```json
{
  "version": 1,
  "action": "replace",
  "owner": "example-owner",
  "packet_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "predecessor_sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "expires": "2027-02-01"
}
```

| Action | `packet_sha256` | `predecessor_sha256` |
| --- | --- | --- |
| `adopt` | Proposed lesson after verifying no current entry | Omit |
| `replace` | Changed lesson with the same ID and audience | Exact current packet |
| `retire` | Exact current packet | Omit |

Decision and lesson expiry both start at midnight UTC on the named date.
Every action needs an unexpired decision. Only a current lesson being removed
or replaced may have expired. A decision cannot extend a lesson's lifetime.

## Examples

Choose one command. Set `DECISION` and `PIN` for that action, and `PACKET`
to the proposal for adoption or replacement. Supply the expected owner and
audience independently.

```sh
uv run --offline --no-project --no-python-downloads --script scripts/govern.py adopt --current none --packet "$PACKET" --decision "$DECISION" --reviewed-decision-sha256 "$PIN" --owner example-owner --audience example-team

uv run --offline --no-project --no-python-downloads --script scripts/govern.py replace --current "$CURRENT" --packet "$PACKET" --decision "$DECISION" --reviewed-decision-sha256 "$PIN" --owner example-owner --audience example-team

uv run --offline --no-project --no-python-downloads --script scripts/govern.py retire --current "$CURRENT" --decision "$DECISION" --reviewed-decision-sha256 "$PIN" --owner example-owner --audience example-team
```

An error stops the check. `eligible` means the supplied evidence matched at
check time. The checker cannot discover current state, prevent replay or
authorize changes. Recheck the active version before acting. Handle any
import, removal, route change or pin update separately through local review.
Retirement cannot revoke historical copies.
