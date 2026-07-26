---
name: wuyong-habit-lite
description: 旧输入兼容模块：归一化到 Wizard 的可选真实委派决策，不定义固定 Agent 数或独立方法。
---

# wuyong-habit-lite

```yaml
canonical_skill: wuyong-habit
normalized_profile_hint: lite
compatibility_entry: true
```

`wuyong-habit-lite` 只保留为旧输入别名。它不要求启动 Subagent，不定义角色覆盖、补位目标、Review 波次、Worktree 或计划格式。

若存在互不依赖且无 `owned_paths` 冲突的工作单元，Wizard 可以调用 Runtime Foundation 做真实委派。每次委派必须绑定唯一 `assignment_id`、真实 `runtime_agent_id|spawn_call_id`、`work_unit_id` 和 `result_reference`。

宿主无真实 Subagent 能力时默认：

```yaml
delegation_status: single_agent_fallback
```

只有用户明确设置 `real_parallel_required: true` 时才阻断。该字段至少要求两个不同 assignment 与 runtime identity、独立且路径无冲突的 work units，并由 `started_at` / `ended_at` 证明实际时间重叠；单个 Agent 或串行委派不能满足。Worker 结果不能替代 Verification Gate。

`single_agent_is_not_real_parallel: true`
