# T3 handoff request index

**Choose one row and share just that page.** This index authorizes no action.
For any setup or evaluation request, provide a link pinned to the full commit
approved for that environment. Use that same commit for the guide, tests and
skill files. If it cannot be verified against an independent approval record,
stop before execution. Communication checks are separate.

Each page has one outcome and a stopping point. Record the request ID, what
was observed, what remains unknown and the next decision locally. Independent
items may be declined or deferred. Do not send a report by default.

## Communication only

| Request | Evidence |
| --- | --- |
| [COM-1 · Check read access and communication permissions](communication-check.md) | Observed source and four local permission decisions. No sending or setup. |
| [COM-2 · Acknowledge a notice privately](requests/round-trip.md) | The notice reader asks for an echo in the acknowledgment, then retrieves and verifies the publisher's reply for that attempt. The three-attempt pilot requires three consecutive matches. |
| [COM-5 · Test recipient-initiated support](requests/support.md) | The reader asks a separately authorized synthetic support question and verifies the answer. |

Start with COM-1. An authorized anonymous read is a valid result. COM-2 and
COM-5 each require separate approval. Receipt alone cannot confirm a round
trip. A local rehearsal, closed issue, download or passing test cannot
establish that another environment received or adopted a release.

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

The [portfolio skill](../skills/wd-portfolio/README.md) packages one
[server definition](../skills/wd-portfolio/wd-portfolio.ts) with its Python
installer and dashboard. Staging the skill folder alone leaves the server
unchanged. The [installation step](requests/install.md) registers all three
workflows on the approved T3 host.

| T3 workflow | What starts it | Result |
| --- | --- | --- |
| `wd-portfolio` | A coordinator request | Validates and records work changes in the T3 Workflow Store. |
| `wd-assignment` | An explicit investigation request | Asks an agent for a read-only investigation in approval-required mode and records its result. This uses model tokens. |
| `wd-pulse` | A manual check or an optional six-hour schedule | Checks the board for stale work and decisions, then refreshes the configured private summary without calling a model. |

Keep profiles, evidence, installation state and boards separate by policy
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
