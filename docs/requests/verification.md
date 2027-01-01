# VE-3 · Test one synthetic review rule

Independent of the coordinator. In an approved local runner with Python
and Git, verify the source or its exact mirror against the full commit
approved for this exercise.
No T3 server, login, agent or installation is needed.

From the repository root run `python3 -IBS tests/t3_pilot.py`. Require exit
zero and the line `Simulator review verified both documents and refused shared terms alone`.
The [check](../verification-loop.md) must accept the complete simulator
packet and refuse one missing the boundary guidance for the expected reason.

Report both observations to the local owner, including any check that could
not run. Stop there. A local team rule, CI enforcement and adoption are
separate decisions.

Local record for **VE-3** · observed result · unresolved blocker · next decision.
