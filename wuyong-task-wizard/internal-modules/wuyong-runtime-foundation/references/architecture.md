# V8.0 Runtime Foundation Architecture

Purpose: provide shared deterministic runtime infrastructure for aiskill without reviving the old Supervisor / broker / bridge / worktree scheduler control plane.

Components:

- runtime core: run/slice/wave state, manifests, event log, artifact routing.
- spawn driver: agent delegation adapter and prompt packet generator.
- worktree adapter: Git isolation adapter for read-only scan and gated candidate patch worktrees.
- agent result cache: SQLite evidence input cache, never a verification result.
- runner primitives: fixed workflow building blocks.

Consumers:

- task-wizard: optional internal foundation for runtime state, cache, worktree scan, primitive plans.
- habit: uses spawn driver after canonical adaptive concurrency planning.
- playdown: expresses pipeline steps through primitives.
- workflow-runtime: advanced dynamic workflow facade.
- code-map / codereview: read-only branch / commit / PR analysis and evidence cache.

Non-goals: no old Supervisor, no broker, no bridge, no tmux worker pool, no browser control plane, no default external-agent-driver, no worker commit/push.
