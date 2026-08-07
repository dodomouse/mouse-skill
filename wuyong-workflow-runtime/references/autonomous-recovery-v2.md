# Bounded Recovery

Bounded recovery 是 Workflow Runtime 的确定性状态机，不是独立 Skill，也不是普通任务循环教程。

## Admission

只有 Wizard 已授权 managed persistence，完整 admission 边界和 model-provided work units 均通过校验时才可初始化。Policy/Path/Security block、缺少 Verification oracle、credential/production mutation、publish 或缺少可信 Host capability 都 fail closed。

## Canonical limits

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
unknown_outcome_policy: reconcile-before-retry
```

每个 attempt 绑定唯一 idempotency key、action hash、failure fingerprint、side-effect class、evidence links、progress delta 与 outcome certainty。

同一 failure fingerprint 达到 3 次、连续 2 次没有可验证进展、达到第 10 次 iteration、预算耗尽或出现未 reconciliation 的 unknown outcome 时，circuit 必须停止。

## Unknown outcome

Timeout、transport loss 或 Host 返回不确定结果时：

1. 状态写为 `reconciliation-required`；
2. 禁止 replay 与 completion claim；
3. 通过 process identity、system state、artifact evidence 和 verification receipt 对账；
4. 只有确定没有副作用或已确认结果后，才能选择下一步。

非幂等动作、Policy/Path/Security block、credential/publish 类失败永久不得自动 replay。

## Evidence and authority

状态签名、runner telemetry、budget receipt、verification result 与 artifact integrity 都必须可复算。Caller 自报 counters、worker stop signal、cache 或 checkpoint 不能替代 Verification Gate。

Worker 不 commit、不 push。完成状态只能由 Verification Gate 根据真实命令、Acceptance、Changed File 与 Scope evidence 决定。
