# Internal Execution Adapter

Unregistered deterministic host adapter for Managed Workflow. It is not a routable Module and ordinary Direct Execution does not load it.

The package retains argv-based command execution, shell opt-in policy checks, timeouts, bounded/truncated output, artifact capture, path and `no_touch` enforcement, sensitive-output redaction, API/domain/private-network boundaries, process handling, state-delta evidence, command/result schemas and boundary self-tests.
