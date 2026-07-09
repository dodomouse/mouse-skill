# Wizard Integration

wuyong-runtime-foundation is an internal optional foundation for wuyong-task-wizard, not a public menu item.

Wizard lazy-loads it only when a route needs runtime state, resume, agent evidence, worktree scan, cache lookup/store, primitive plan, readonly ref analysis or project-local foundation init.

Blank startup, menu selection, clarification and plan-only do not initialize foundation and do not spawn agents.
