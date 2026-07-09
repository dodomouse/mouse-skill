# Spawn Driver

spawn driver translates materialized work units into spawn requests. It supports dry-run, host-mediated, auto-host-readonly, host-mediated-gated and external-agent-driver-gated.

`auto-host-readonly` may only be used for read-only work units. If host delegation capability is unknown, it returns `host_capability_required`.

`host-mediated-gated` is required for write work units and needs Slice Contract, allowed/no-touch boundaries, Policy Decision and verification command.

No mode may treat role play, empty evidence, duplicate ids or partial spawn status as active evidence.
