# ENT-8 · Check the dashboard against one work item

Use a trial coordinator with a verified synthetic item and authorized read
access to everything included in the view. Confirm the installed tools
match the full commit approved for the trial. No writes to T3,
polling, live refresh service, provider calls or external hosting.

From the bound checkout, compare `get ID` with `roadmap` and a fresh `html`
export from [wd.py](../../skills/wd-portfolio/wd.py). Keep the export in
a private directory with umask 077. Confirm ID, state and next action agree.
Check the timestamp. A missing roadmap mapping may place the item under
Unplaced. A stale or missing view requires a separate approved refresh.

Show the owner the matching row or the exact discrepancy locally. Confirm
that reopening an old export cannot refresh it. Stop before changing the
layout or enabling a schedule. Never share a board across environments.

Local record for **ENT-8** · observed result · unresolved blocker · next decision.
