# Choosing upstream workflows

Reviewed [t3dotgg/tstack at b4260d8](https://github.com/t3dotgg/tstack/tree/b4260d887cf22bd26617cdf86847138577d46414/skills).
Recheck permissions and trigger phrases at the version you intend to use.
These notes do not install, invoke or modify upstream skills.

| Goal | Observations | Recommendation |
| --- | --- | --- |
| Resume an old thread with `catch-up` | A read-only relevance check on two snapshots correctly distinguished a fixed case from an unresolved one. The upstream procedure can also close work, publish comments, rebase and clean up. | Start by checking whether the task still exists. Use the original workflow only where its actions are approved. |
| Prepare a PR for a human decision with `full-stop` | The upstream instructions stop before merge but can push, rewrite a branch, change auto-merge or remove a PR from a queue. The trigger can occur in ordinary speech. | Use the verification checklist as a review reference. Only enable the workflow on a host where those writes are permitted. |
| Complete delivery with `full-send` | This workflow includes merge authority and branch updates. A green check alone cannot determine whether the reviewer has authority to act. | Keep it disabled where a human must merge. |
| Get a second opinion with `sol-loop` | Two manual reviews following the procedure reached the same verdict with and without added context. This small comparison does not establish a quality improvement. | Use independent review for high-impact changes. Stop when the reviewer has no new evidence. |

## How to evaluate locally

Use a disposable repository with two revisions. Fix an issue in one and keep
it reproducible in the other. Ask a fresh reviewer which task still needs work,
what evidence supports that decision, and which proposed actions require permission.
Check both answers against the actual tests and confirm no side effects.
For delivery, compare proposed actions with local branch and approval rules
before considering a separate live trial.

The delivery comparison used instruction inspection and decision simulations.
No live push, queue operation or merge was tested with those workflows.
Rehearsals cannot establish that live permissions, integrations or automation work.
