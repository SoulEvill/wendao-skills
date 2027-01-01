# ENT-6 · Stage one reviewed coordinator

Use an approved trial host with Workflows enabled. Confirm backup and
rollback first. Use source revision
`75199ce3e5f866a7bc22618e91bd58f92fe8a268` or its approved exact mirror.
Review the [deployment reference](../../skills/wd-portfolio/README.md)
and [server code](../../skills/wd-portfolio/wd-portfolio.ts). The definition
registers the coordinator, assignment and pulse together. It runs with server
permissions. Stop if any part is unapproved.

Stage only the reviewed skill folder and a new private local profile with
an authorized coordinator checkout, local T3 project ID and private view.
Confirm the target and identities independently. Keep scheduled pulse,
worker reports and CLI payloads off. From that folder run only the profile
check first.

```sh
python3 -IB install.py --check "$HOME/.config/wd-portfolio.json"
```

**Stop unless validation passed and installation is explicitly approved.**
Only then install the definition.

```sh
python3 -IB install.py "$HOME/.config/wd-portfolio.json"
```

Confirm the profile check and exact file on disk separately. Report a
conflict without overwriting it. Stop before a workflow run or data entry.
Keep the result local. Installed files alone cannot prove persistence.

Local record for **ENT-6** · observed result · unresolved blocker · next decision.
