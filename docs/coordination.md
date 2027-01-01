# T3 handoff request index

**Choose one row and share just that page.** This index authorizes no action.
Each page has one outcome and a stopping point. Record the request ID, what
was observed, what remains unknown and the next decision locally. Independent
items may be declined or deferred. Do not send a report by default.

## Communication only

| Request | Evidence |
| --- | --- |
| [COM-1 · Check read access and communication permissions](communication-check.md) | Observed source and four local permission decisions. No sending or setup. |
| [COM-2 · Test a permitted acknowledgment](requests/round-trip.md) | One verified reply to a fresh sample from the publisher. |
| [COM-5 · Test recipient-initiated support](requests/support.md) | A separately approved synthetic question gets an answer. |

Start with COM-1. Neither subsequent exercise is automatic. Read-only access
is a valid result. A closed issue, download or passing test cannot establish
that another environment received or adopted a release.

## Optional adoption requests

| Request | Evidence |
| --- | --- |
| [ENT-4 · Assess the host](requests/host.md) | Local trust and runtime constraints. |
| [ENT-9 · Trial on disposable servers](requests/disposable.md) | Two native tests executed with no skips in the suite. |
| [ENT-5 · Check Workflows](requests/workflows.md) | Feature state on the right server. |
| [ENT-6 · Stage the reviewed files](requests/install.md) | Profile validated and definition installed without overwriting a conflict. |
| [ENT-7 · Check persistent coordination](requests/persistence.md) | A fresh session reads the accepted change. A stale edit fails. |
| [ENT-8 · Check the dashboard](requests/dashboard.md) | A new private view agrees with a known item. |
| [ENT-3 · Decide adoption locally](requests/adoption.md) | Explicit scope, decision and separate observation of actual use. |

## Independent verification requests

| Request | Evidence |
| --- | --- |
| [VE-3 · Verify a synthetic example](requests/verification.md) | Incomplete evidence fails. Complete evidence passes. |
| [VE-2 · Evaluate one local rule](requests/local-rule.md) | Both controls checked in an approved runner. |

## Which parts enforce behavior?

The runtime is pinned to [75199ce](https://github.com/SoulEvill/wendao-skills/tree/75199ce3e5f866a7bc22618e91bd58f92fe8a268/skills/wd-portfolio).
These documentation changes do not change the runtime. Keep profiles, evidence, installation state and boards separate by policy
and host configuration. The tools cannot guarantee host isolation.

- T3 supplies Workflows and the server's Workflow Store. The custom
  [TypeScript definition](../skills/wd-portfolio/wd-portfolio.ts) checks
  revisions, work limits, holds, open children and evidence on closure.
  Privileged callers can bypass application rules. This is no access-control
  boundary between tenants.
- The [Python adapter](../skills/wd-portfolio/wd.py) checks checkout and
  profile scope. The [dashboard](../skills/wd-portfolio/dashboard.py)
  renders a private snapshot. The [roadmap](../skills/wd-portfolio/views.py)
  combines local layout with a timestamped summary. Dependencies guide
  planning. No chart launches work.
- [Agent instructions](../skills/wd-portfolio/SKILL.md) describe when to
  ask, verify and report. A person decides whether evidence is sufficient
  and whether sharing is permitted. A formatted line cannot prove identity.
- The optional [release status format](../skills/wd-portfolio/exchange.md)
  identifies a release and sequence. It has no component field. Keep separate
  local items for the requests above. Never infer every result from one
  release status. An approved conversation must establish the recipient
  and scope independently. There is no automatic sender or inbox.
