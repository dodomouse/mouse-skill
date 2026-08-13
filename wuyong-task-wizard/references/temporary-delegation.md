# Temporary delegation

Temporary delegation 是 Direct Execution 的普通性能能力，不创建 task id、`codex_context`、`codex_artifact`，也不触发 Managed Workflow。

- 非 trivial 且发现一个有价值的 safe-overlap 辅助工作时尽早 spawn；无需两个正式 work units 或完整计划。trivial、无机会、本质串行或 Host unavailable 时单 Agent；Host unknown 可轻量尝试一次。
- Readonly helper 默认 non-blocking、`write_scope=[]`、无 write lease；只有结果决定下一步且无替代 evidence 时等待。非关键 timeout/failure 仅使 delegation degraded。
- Writer 需新 assignment、concrete ownership，且仅在 scope 不相交、无关键依赖时并行；冲突只串行相关 writer，其他 helper 继续。
- Assignment 只含 goal、read/write scope、output contract、blocking dependency；晚到且已失效的结果可不采用。
- Main 负责集成、Verification、knowledge accumulation、Scope audit。Worker 不写 Maps，不 commit/push/publish，self-report 不是完成证据。
- `active` 只由真实 Host spawn observation 建立；Agent 数动态决定，无 A/B 时 speedup 为 `unverified`。
