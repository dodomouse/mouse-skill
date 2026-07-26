# Habit Integration

wuyong-habit remains the canonical profile resolver and adaptive concurrency planner.

Foundation spawn driver consumes materialized work units and emits spawn requests. It does not replace habit cleanup, lifecycle gates or evidence checks.

无真实宿主委派能力时默认降级为 `single_agent_fallback`，不得用 role play 声称启用了 agent；只有用户明确要求真实并行时才 blocked。
