# Managed Workflow Trigger

仅在任务需要持久化、恢复、有界自动恢复或多个真实独立 Work Unit 时读取本文件。

## Admission

满足任一条件才启用：

- 用户显式要求 Workflow 或 bounded loop；
- 需要跨会话 resume / takeover；
- 多阶段长任务需要持久化状态和 Evidence Links；
- 多个独立 Work Unit 需要真实委派和冲突控制；
- 需要 `max_iterations=10`、`same_failure_limit=3`、`no_progress_limit=2` 的有界恢复。

否则使用 Direct Execution，不创建任务号、Context、Artifact、Ledger 或 Workflow state。

## Runtime Contract

Managed Work Unit 至少包含目标、Owned Paths、依赖、验收、Integration Owner、唯一 Assignment、真实 Runtime Identity、状态与 Result Reference。active / inflight 单元持续参与依赖和路径冲突检查。

Failure Fingerprint、Unknown Outcome Reconciliation、Evidence Links 和 circuit breaker 由 `wuyong-workflow-runtime` 保存。最终完成权限仍属于 Verification Gate。
