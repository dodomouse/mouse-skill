# Bounded Recovery

Bounded recovery 是 Workflow Runtime 的确定性状态机，不是独立 Skill，也不是普通任务循环教程。

## Admission

只有 Wizard 已授权 managed persistence，完整 admission 边界和 model-provided work units 均通过校验时才可初始化。Policy/Path/Security block、缺少行为变更所需的 Verification oracle、credential/production mutation 或 publish 仍 fail closed。没有 fresh independent verifier 时采用 self-review + targeted tests，不构成 admission hard gate。

## Canonical recovery signals

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
threshold_semantics: advisory-recovery-signals
unknown_outcome_policy: reconcile-before-retry
```

每个 attempt 绑定唯一 idempotency key、action hash、failure fingerprint、side-effect class、evidence links、progress delta 与 outcome certainty。

同一 failure fingerprint 达到 3 次时要求改变 hypothesis 并深入检查；连续 2 次没有可验证进展时要求 replan 或收集新 evidence；达到第 10 次 iteration 时总结现状，只要仍有合理新路径就继续。上述阈值不是普通本地任务的 terminal state。

实际预算在 Managed admission 物化，绑定时间由 runtime 内部读取真实 UTC，admission/CLI JSON 不得提供 Host 时钟。只有已绑定真实用户授权的 envelope 才能使用 `user_explicit/hard_stop/budget_exhausted`；未绑定授权的 caller envelope 降为 `host_safety_default/pause_replan/replan_required`。恢复复用同一 envelope，Direct Execution 不物化预算。

硬停止只保留给用户定义预算耗尽、未知的非幂等外部 outcome、production、payment / external cost、credential mutation 与不可逆外部操作。

## Unknown outcome

Timeout、transport loss 或 Host 返回不确定结果时：

1. 状态写为 `reconciliation-required`；
2. 禁止 replay 与 completion claim；
3. 通过 process identity、system state、artifact evidence 和 verification receipt 对账；
4. 只有确定没有副作用或已确认结果后，才能选择下一步。

outcome 未知的非幂等外部动作、Policy/Path/Security block、credential/publish 类失败不得自动
replay。结果已知的本地非幂等失败进入 change-hypothesis/replan；不能仅因 side-effect class
要求用户决定。

## Evidence and authority

状态签名、runner telemetry、budget receipt、verification result 与 artifact integrity 都必须可复算。Caller 自报 counters、worker stop signal、cache 或 checkpoint 不能替代 Verification Gate。

Worker 不 commit、不 push。完成状态只能由 Verification Gate 根据真实命令、Acceptance、Changed File 与 Scope evidence 决定。
