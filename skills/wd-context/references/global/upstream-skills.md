# Choosing upstream workflows

Reviewed [t3dotgg/tstack at b4260d8](https://github.com/t3dotgg/tstack/tree/b4260d887cf22bd26617cdf86847138577d46414/skills).
Recheck permissions and trigger phrases at the version you intend to use.
These notes do not install, invoke or modify upstream skills.

| Goal | Observations | Recommendation |
| --- | --- | --- |
| Resume an old thread with `catch-up` | The relevance check can reveal a base fix or competing work. The upstream procedure also assumes permission to close work, post, rewrite branches and clean up. | Consider the read-only check separately. A request for status grants none of those writes. |
| Recover a checkpoint with `poteto-mode` session pickup | An assigned handoff can preserve a decision that a passing check missed. The wider workflow assumes particular tools, delegation and external permissions. | Use only the approved task trail. Test inherited claims against the artifact. Leave automation and other workspaces out. |
| Prepare a PR for a human decision with `full-stop` | The upstream instructions stop before merge but can push, rewrite a branch, change auto-merge or remove a PR from a queue. The trigger can occur in ordinary speech. | Use the verification checklist as a review reference. Only enable the workflow on a host where those writes are permitted. |
| Complete delivery with `full-send` | This workflow includes merge authority and branch updates. A green check alone cannot determine whether the reviewer has authority to act. | Keep it disabled where a human must merge. |
| Get a second opinion with `sol-loop` | Two manual reviews following the procedure reached the same verdict with and without added context. This small comparison does not establish a quality improvement. | Use independent review for high-impact changes. Stop when the reviewer has no new evidence. |

## Resuming work safely

The source review covered [catch-up](https://github.com/t3dotgg/tstack/blob/b4260d887cf22bd26617cdf86847138577d46414/skills/catch-up/SKILL.md)
and Cursor's [poteto-mode](https://github.com/cursor/plugins/blob/6806285baa693aa11896f68bdb1b9d12d54ff779/pstack/skills/poteto-mode/SKILL.md)
with its [session pickup](https://github.com/cursor/plugins/blob/6806285baa693aa11896f68bdb1b9d12d54ff779/pstack/skills/poteto-mode/playbooks/session-pickup.md).
These are optional references. No upstream text or executable is bundled.

1. Compare the task head with the current approved base and any competing change.
   An open issue can outlive a fix. A passing check belongs to one revision.
   A squash can preserve the content under another commit. Check installation
   separately against the receiving artifact.
2. Use the assigned checkpoint to distinguish completed work from claims that
   still need proof. Check every acceptance condition, including edge cases.
   Preserve dirty work. Report missing evidence and respect any owner hold.
3. Report the last verified result, remaining work, uncertainties and one next
   step. Keep proposed actions separate from authorization.

An offline rehearsal used 11 synthetic snapshots and executable Git revisions.
The plain head check matched 7 expected decisions. Checking the base, peer
and installation as well matched 9. Adding only the handoff example to the
plain check matched 8. Together the checks matched 11.
For example, an export appeared sorted but removed duplicate rows. Testing
the handoff example exposed that loss on both a task head and a proposed base.
These counts describe deterministic fixture logic. No agent comparison,
upstream invocation, live service or installed change was tested.

For a separate SK-5 comparison, use the reviewed toolkit revision's
`tests/package/context_replay/README.md`. The receiver independently reviews
the protocol, verifies the pinned sources and decides whether to run it.
Record decisions for relevance and pickup separately. Accepting this topic
only makes it available on explicit request. Withdraw it by reverting the
local import and removing its optional route if unused. Recheck ordinary reads
and start fresh sessions after changing a map. Keep local policy intact.

## Delivery limits

The delivery comparison used instruction inspection and decision simulations.
No live push, queue operation or merge was tested with those workflows.
Rehearsals cannot establish that live permissions, integrations or automation work.
