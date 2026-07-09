# Mode Contract

`wuyong-habit` separates skill identity from execution profile.

```yaml
canonical_habit_skill: wuyong-habit
habit_profile: lite | full | ultra
requested_skill: wuyong-habit | wuyong-habit-lite | wuyong-habit-full | wuyong-habit-ultra
activation_source: explicit-skill | explicit-profile | wizard-route | playdown-route | inherited
legacy_alias_used: true | false
```

Legacy entries are compatibility shims only. They must call the canonical resolver and must not maintain independent planner, cleanup, evidence, lifecycle, or publish logic.
