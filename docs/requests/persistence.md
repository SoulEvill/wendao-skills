# ENT-7 · Prove that a work item survives a fresh session

Use only the staged trial coordinator in an isolated environment.
Confirm its full commit matches the approved installation record.
Review the [write boundary](../../skills/wd-portfolio/README.md#confirm-the-boundary-before-writes)
first. CLI argument visibility needs an owner decision. Without permission
for the server workflow, synthetic writes and the CLI transport, stop.

From the bound coordinator checkout use the installed [commands](../../skills/wd-portfolio/SKILL.md#write-protocol).
With the approved profile, run one manual pulse, then create a fresh synthetic
Inbox item with a unique ID using the bound project. Read it back with
`get`. Change its next action using the current revision. Try a different edit
using the old revision and require a stale revision refusal. In a fresh
session read the same ID from the same server. Require the accepted revision
and exact accepted action. Do not use the prior conversation as evidence.

Report **passed**, **failed** or **not run** to the local owner with the
two observations. Do not touch real items, start agents or publish anything.

Local record for **ENT-7** · observed result · unresolved blocker · next decision.
