# VE-2 · Verify one local rule

After a successful synthetic trial, select one recurring instruction with
the local owner. Identify an observable requirement, an example that should
pass and one that violates only that requirement. Keep all examples local.

In an approved trusted runner outside the proposed change, check both cases
against the same revision and confirm the failure reason. The
[simulator example](../verification-loop.md) illustrates the pattern.
If the rule requires judgment, keep a human review step.

Report both results and which changes should trigger a rerun. Stop before
changing CI or merge policy. Do not publish the rule or send results.

Local record for **VE-2** · observed result · unresolved blocker · next decision.
