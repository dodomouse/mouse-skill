# wuyong-habit-lite Mode Contract

`lite` 只是旧输入提示，不对应固定 Agent 数。

默认单 Agent 连续执行。只有具体工作单元满足依赖、路径和共享状态隔离时才并行；宿主无委派能力时使用 `single_agent_fallback`。仅 `real_parallel_required=true` 时阻断；该硬条件要求至少两个不同 assignment 与 runtime identity，并有独立性、路径无冲突和执行区间重叠证据，单 Agent 不满足。
