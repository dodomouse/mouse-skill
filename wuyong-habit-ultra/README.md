# wuyong-habit-ultra

Compatibility entry for:

```yaml
canonical_skill: wuyong-habit
forced_profile: ultra
compatibility_entry: true
```

Use `$wuyong-habit-ultra` only as an explicit legacy alias. The canonical implementation is shared with `wuyong-habit + profile=ultra`.

When the active slice is executable, explicit ultra requires a real multi-agent activation attempt. The planner must materialize semantic shard / worker / verifier / auditor work units, compute waves, and request spawn / host-mediated delegation when host capability is available. If it cannot spawn or must downshift, the output must include a Downshift Record with host capability, materialized work units, effective target count, refill decision, and reasons.

## 自检

```bash
bash wuyong-habit-ultra/scripts/self-test.sh
```
