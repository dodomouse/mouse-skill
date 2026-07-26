---
name: wuyong-habit-ultra
description: 公开兼容 modifier：归一化到 Wizard 的可选高并行提示；只对真实独立 Work Unit 使用委派。
---

# wuyong-habit-ultra

`wuyong-habit-ultra` 是旧输入兼容 modifier，不是独立执行方法。直接调用统一归一化为：

```yaml
canonical_skill: wuyong-habit
normalized_profile_hint: ultra
execution_preference: parallel-independent
compatibility_entry: true
```

Ultra 的唯一调度语义是 `parallel-independent preference`。它只提供兼容归一化，不声明并发数量、角色清单、池化调度、Worktree 或 Review 波次。

## 执行规则

只有当前任务存在多个具体、互不依赖、无共享写状态且无 `owned_paths` 冲突的 Work Unit 时，Wizard 才选择 `parallel-independent`。否则使用当前 Agent 连续执行。

```yaml
work_unit_id:
owned_paths: []
dependencies: []
acceptance:
assignment_id:
runtime_agent_id_or_spawn_call_id:
status:
result_reference:
```

- 每次真实委派必须有唯一 `assignment_id` 和真实 `runtime_agent_id|spawn_call_id`。
- 同一 runtime thread 可以串行复用，但不能同时承载两个 inflight assignment。
- inflight Work Unit 持续参与 dependency、owned-path 与共享状态冲突检查。
- Worker 结果只是 Verification Gate 的 evidence input，不能自证完成。
- Worktree 只在并发写、大型高风险改动或脏工作区需要隔离时按风险启用。

## 能力降级

宿主无真实 Subagent 能力时默认：

```yaml
delegation_status: single_agent_fallback
```

任务继续由当前 Agent 连续执行，不因数量、capacity、inventory 或 provider 状态阻断。只有用户明确声明 `real_parallel_required: true` 时，缺少真实并行能力才允许 `blocked`。

同会话角色扮演、角色清单、计划项、重复 identity、空 evidence 和 Agent 数量声明都不算真实委派。

## Runtime 与完成边界

真实 spawn、Worktree、冲突检查和 Agent result cache 由 `wuyong-runtime-foundation` 提供；跨会话状态、resume 和有界恢复只由 `wuyong-workflow-runtime` 在 Managed Workflow 中启用。

本 modifier 不授予 commit、push、publish、生产、凭据或仓库外写入权限。完成声明仍必须通过 Verification Gate。
