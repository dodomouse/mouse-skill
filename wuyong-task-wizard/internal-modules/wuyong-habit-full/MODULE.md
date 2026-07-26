---
name: wuyong-habit-full
description: 旧输入兼容模块：归一化到 Wizard 的长任务委派提示，不定义固定 Agent 数、角色或强制 Workflow。
---

# wuyong-habit-full

```yaml
canonical_skill: wuyong-habit
normalized_profile_hint: full
compatibility_entry: true
```

`wuyong-habit-full` 只保留为旧输入别名。它不自动创建任务号、计划、Context/Artifact、Worktree、Reviewer Agent 或固定 Agent 队列。

若任务已经因跨会话恢复、多阶段持久化或多个真实独立 Work Unit 进入 Managed Workflow，Workflow Runtime 可以按 `dependencies` 和 `owned_paths` 派发无冲突工作。真实委派必须包含唯一 `assignment_id`、真实 `runtime_agent_id|spawn_call_id`、`work_unit_id`、`status` 和 `result_reference`。

共享写入、集成和发布准备必须由单一 owner 串行完成。Worktree 只按并发写、工作区状态或高风险隔离需要启用。

宿主无真实 Subagent 能力时默认 `single_agent_fallback`，继续由当前 Agent 连续执行；只有用户明确声明 `real_parallel_required: true` 时才阻断。该硬条件至少要求两个不同 assignment 和 runtime identity，work units 彼此独立、路径无冲突，并有 `started_at` / `ended_at` 证明执行区间重叠；单个 Agent 或串行委派不满足。

`single_agent_is_not_real_parallel: true`

Worker 自报完成不能替代实际验证，完成权属于 Verification Gate。
