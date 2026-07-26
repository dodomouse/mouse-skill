# wuyong-habit-ultra

Compatibility entry for:

```yaml
canonical_skill: wuyong-habit
normalized_profile_hint: ultra
execution_preference: parallel-independent
compatibility_entry: true
```

Use `$wuyong-habit-ultra` only as an explicit legacy alias. The canonical implementation is shared with `wuyong-habit + profile=ultra`.

Ultra is a `parallel-independent` preference, not a fixed concurrency contract. Delegation is used only when the current task has multiple concrete work units that are independent, have no shared mutable state, and have no `owned_paths` conflicts. It does not define numeric staffing, pool maintenance, a role inventory, or a capacity target.

When real delegation is unavailable, execution falls back to the current agent. Only a user requirement for real parallel execution may make unavailable delegation blocking.

## 自检

```bash
bash wuyong-habit-ultra/scripts/self-test.sh
```
