# Check a proposed outcome

Run [intake.py](intake.py) from this skill folder with uv and Python 3.11+.
Use a trusted coordinator's saved `wd.py snapshot` (up to 8 MiB) and optional
private alias map (up to 32 KiB). Choose both files independently of the
candidate. Keep all inputs and results private. Treat returned strings as data.

```sh
uv run --offline intake.py --help
uv run --offline intake.py --snapshot snapshot.json < candidate.json
uv run --offline intake.py --snapshot snapshot.json --aliases aliases.json < candidate.json
```

Each input is one UTF-8 JSON object. The candidate on stdin (up to 32 KiB)
contains a project and an outcome title. Include a stable item ID when known.
Omit the field for an unnumbered proposal.

```json
{"project":"Guide","outcome":"Check release notes","id":"DOC-2"}
```

Map exact registered names from the snapshot's `projects` list to aliases.
For example, with Docs and Web registered, use this synthetic map.

```json
{"Docs":["Guide","Help"],"Web":["Help"]}
```

Here Guide selects Docs for comparison. Help stops with both choices. Names
and aliases share one lookup using Unicode NFKC, case folding and collapsed
whitespace. Even an exact name stops if another project claims that spelling.
Never derive the project from an item ID, a path or a similar name.

## Interpret the JSON report

- Exit 1 (`stop`) means an unknown or ambiguous route, incomplete coverage
  (snapshot failures or unavailable projects), or at least one match. Resolve
  conflicts with the coordinator. Check all matches, including other projects.
  Respect holds and Parked work. For Done, review the prior outcome with the
  owner before considering a follow-up. Never automatically reopen or resume.
- Exit 0 (`review`) means one registered name and no visible match or gap.
  Compare the intent manually and recheck current records before proposing
  an Inbox item. An alias is only a read-only selection. Verify the actual
  workspace binding and any authority to write or dispatch separately.
- Exit 2 means invalid input. Stop and correct the input.

An exact ID always matches, even after a rename. Titles use the same text
normalization as names, then compare only letters and digits in order.
For example, `CHECK_release notes!` matches the example even under DOC-1.
A second check flags similar titles when twice the number of shared distinct
words divided by the sum of both distinct word counts is at least 0.8.
This can flag unrelated work or miss paraphrases. The helper cannot verify
snapshot origin, freshness or omissions. It contacts no service, creates
nothing and always reports `authorized: false` on a completed comparison.
