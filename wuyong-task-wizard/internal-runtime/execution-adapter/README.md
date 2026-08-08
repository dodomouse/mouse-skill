# Internal Execution Adapter

Unregistered deterministic host adapter for Managed Workflow. It is not a routable Module and ordinary Direct Execution does not load it.

The package retains argv or ordinary command-string execution, timeouts, bounded/truncated output, artifact capture, repository and `no_touch` enforcement, sensitive-output redaction, API/domain/private-network boundaries, task-owned process lifecycle, state-delta evidence, command/result schemas and boundary self-tests. Repository-local shell/test/build and process start are allowed by the current task.

`start_process` registers task identity, PID, OS creation identity, executable and command digest in a trusted same-process registry, and writes `process-ownership.json` only as evidence projection. `stop_process` and PID-based observation require the live identity to match the trusted registry; caller booleans, copied/forged JSON, PID reuse and terminated-record replay cannot establish ownership. A cross-process CLI therefore cannot promote its serialized record to authority. Stopping an unrelated process requires the host to bind the current explicit task request through the canonical Policy engine.

`policy_evaluation` / `policy_evaluations` are serialized diagnostic requests only. Ordinary low-risk decisions are recomputed by the canonical Policy engine; true-risk authority is registered separately by the same-process host with a real canonical `AuthorizationContext`. Serialized authorization context, caller-supplied allow results, legacy `policy_decision_status` and `approved_capabilities` are never authority.
