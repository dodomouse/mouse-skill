# Spawn Driver

spawn driver translates materialized work units into spawn requests. It supports dry-run, host-mediated, auto-host-readonly, host-mediated-gated and external-agent-driver-gated.

`auto-host-readonly` may only be used for read-only work units. If host delegation capability is unknown, it returns `host_capability_required`.

`host-mediated-gated` is required for write work units and needs Slice Contract, allowed/no-touch boundaries, Policy Decision and verification command.

No mode may treat role play, empty evidence, duplicate assignment ids or partial spawn status as active evidence. Before dispatch, the host prepares a unique `assignment_id` and injects it into the worker contract. Every result must return that `assignment_id` plus a real `runtime_agent_id` or `spawn_call_id`; assignment identity provides per-dispatch uniqueness and never substitutes for agent evidence. Reusing one thread serially is allowed, but one thread must never hold two inflight assignments. Legacy results without `assignment_id` retain their real agent identity as the delegation key and therefore cannot safely reuse that identity within the same run.
