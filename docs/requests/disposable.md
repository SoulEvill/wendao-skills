# ENT-9 · Evaluate the coordinator on disposable servers

Require separate permission for code execution, temporary Git repositories
and loopback servers. Use a clean approved runner with Python 3.11+, Git,
a trusted T3 executable and a clean checkout verified against the full
commit approved for the trial. No live T3 home, accounts,
work data or production configuration. Stop if the host is unsuitable.

From the source root use the approved absolute path in place of the example.

```sh
PORTFOLIO_TEST_T3=/absolute/path/to/t3 python3 -IB -m unittest discover -s tests/portfolio -v
```

Require a zero exit with no skips. Check that `test_native` and
`test_two_servers` both ran. Report passed, failed and skipped counts
locally. `test_native` includes the [upgrade rehearsal](../../skills/wd-portfolio/README.md#change-a-workflow-and-roll-back).
It recovers the original waiting run, drains work and checks the WIP limit
and retained evidence across upgrade and rollback.
The two-server test simulates a manual relay on a single host.
It cannot verify a cross-organization channel. Stop before installing
anything on the intended server.

Local record for **ENT-9** · observed result · unresolved blocker · next decision.
