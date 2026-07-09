# Release Notes V7.5

V7.5 introduces canonical `wuyong-habit` as the single habit execution contract. The existing `wuyong-habit-lite`, `wuyong-habit-full` and `wuyong-habit-ultra` skills remain discoverable and directly callable, but they are compatibility entries only.

## Canonical Habit

All habit requests normalize to:

```yaml
canonical_habit_skill: wuyong-habit
habit_profile: lite | full | ultra
requested_skill: wuyong-habit | wuyong-habit-lite | wuyong-habit-full | wuyong-habit-ultra
legacy_alias_used: true | false
```

Compatibility mapping:

- `wuyong-habit-lite` -> `wuyong-habit` + `profile=lite`
- `wuyong-habit-full` -> `wuyong-habit` + `profile=full`
- `wuyong-habit-ultra` -> `wuyong-habit` + `profile=ultra`

## Baseline Semantics

The 2 / 4 / 8 profile counts are baseline target preferences, not unconditional hard floors:

- lite: 2
- full: 4
- ultra: 8

The effective target and spawn batch are recomputed from materialized ready work units, dependency-aware waves, runtime capacity, resource pressure, path conflicts, shared mutable resources, verification capacity, risk and task ceilings. A legal downshift below baseline must be explained, but must not be blocked only because it is below 2 / 4 / 8.

## Playdown Integration

`wuyong-task-playdown` keeps `active_slice_limit: 1`. Formal playdown execution defaults to `profile=full`. Large semantic shard slices may temporarily use `profile=ultra`, and later ordinary slices may return to `profile=full`. Profile changes apply to the current active slice only.

## Publish Boundary

Commit, push and PR creation are not part of profile selection. Publish routes must use a separate Publish Package Gate. Worker agents must not commit or push, push requires independent authorization and force push remains blocked.

## Known Limits

V7.5 remains planner, gate, metadata and execution contract work. It does not implement a real runtime scheduler, does not restore Supervisor / broker / bridge / worktree control planes, and does not add a task-wizard menu item.
