# WD Workspace

Install this skill on the machine or in the approved container running the agents.
It owns portable registration and preflight checks. A knowledge reader can run
independently once a map exists. The runtime needs Python 3.9+ and Git. There are
no package dependencies, network operations or T3 dependencies.

Try “Verify the workspace for example/service and show which routes we tested.”
For an isolated review ask “Check this review packet against our pinned map and
the exact base and head before sending it to the reviewer.”

See the [v1 contract](references/contract.md), [example map](assets/workspace.json),
[routing examples](assets/routes.json) and [review check](references/review.md).
The reader's validation and routing functions are included at packaging time.
The catalog test rejects drift between the bundled functions and their source.
