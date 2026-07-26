# Managed Workflow Integration

只有 Managed Workflow 需要持久化 work unit、assignment 与 result evidence。

Workflow Runtime 负责依赖、resume、failure fingerprint 和有界恢复；Habit 兼容层只提供：

- 独立 Work Unit 边界；
- `owned_paths` 冲突检查；
- `assignment_id` 与真实 runtime identity；
- `result_reference`；
- `single_agent_fallback`。

不同切片不得因 profile 名称自动并行。共享写入和最终集成由单一 integration owner 串行完成。
