# wuyong-habit-full Mode Contract

`full` 是旧输入提示，不对应固定 Agent 数、角色目录或强制 Workflow。

只有真实独立 Work Unit 才可并行。共享写状态、重叠 `owned_paths`、未满足依赖和最终集成必须串行。无真实 Subagent 时默认 `single_agent_fallback`；仅 `real_parallel_required=true` 时阻断。该字段至少要求两个不同 assignment 与 runtime identity、依赖独立、路径无冲突，并由可信执行区间证明时间重叠；单 Agent 不满足。

Managed Workflow 可保存 assignment 与结果证据，但 Worker 结果仍须经过 Verification Gate。
