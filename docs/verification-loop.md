# Verify a simulator review

[AGENTS.md](../AGENTS.md) says “Start with a failing example and a permitted
control.” Suppose a synthetic project's `AGENTS.md` adds this local rule.

> For reviews under `evaluation/simulator/`, include shared terms followed by
> simulator boundaries. Omit working notes.

Pick an observable result before running the tools. For a change to
`evaluation/simulator/clock.py`, the [sample routes](../skills/wd-workspace/assets/routes.json)
give an exact list of two documents, `packs/shared/terms.md` then
`packs/simulator/boundaries.md`. A nonempty brief alone would pass even if
the simulator rule went missing.

## Change one thing

The [offline pilot](../tests/t3_pilot.py) checks the Git comparison and the
reader's ordered document paths against that expectation. It submits two
packets for the same comparison to `review --emit`.

- Remove only the boundaries document. Expect a scope mismatch, exit 2 and
  empty stdout. An unrelated error fails the test.
- Submit the complete packet. Expect exit 0, `verified` set to true and the
  original packet returned unchanged.

Run `python3 -IBS tests/t3_pilot.py` from the repository root. A successful
local run exits 0 and includes these lines.

```text
Simulator review verified both documents and refused shared terms alone
PASS local contracts only. Provider access and host isolation require separate checks.
```

## Before reporting or merging

Use approved tools outside the proposed change. Freeze the project, base,
head, map fingerprint, knowledge revision and session independently of the
packet. Use [wd-workspace](../skills/wd-workspace/references/review.md)
`review --paths-only` to derive every changed path. Pass each to
[wd-project-context](../skills/wd-project-context/README.md#try-a-handoff)
at the same pin without a task or resume. Verify its JSON through `review`
on stdin. Stop on gaps or refusal. Repeat if any frozen input changes.

Record the comparison, command, result and unrun checks. A reviewer still
needs to decide whether the boundary rule is correct and test what happens
at the final tick. The pilot measures neither review quality nor merge readiness.
