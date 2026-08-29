# wuyong-workflow-runtime

当前版本：`3.0`。

这是 Wizard 按需使用的 Managed Workflow 确定性运行时，不是独立任务入口。普通 Direct Execution
不加载本 runtime，也不创建 task id、Managed snapshot 或 workflow state；每次 Wizard 激活另由
通用 Session Store 在 project-local roots 保存最近三组 bounded archive，该 archive 不属于本 runtime。

## 保留能力

- admission-before-persistence；
- caller-provided work-unit validation；
- project-local state、CAS、lease 与 resume；
- path ownership conflict detection；
- assignment identity 与 result reconciliation；
- evidence ledger 与 artifact links；
- unknown-outcome reconciliation；
- bounded recovery；
- host-agent adapter；
- fail-closed persistence。

Canonical workflow state 必须包含 identity/root/timestamp 绑定完整且未过期的 active lease；
普通 load 和任何 mutation 都拒绝 missing、malformed、expired 或 released lease。过期 lease
只能通过带 expected revision 的独立 `reacquire-lease` CAS 操作恢复，普通 save 不会静默创建或
复活 lease。

Runtime 不生成普通任务计划、角色、work units 或 Review 方法。模型提供 work units；Runtime 只校验：

```yaml
required_work_unit_fields:
  - work_unit_id
  - depends_on
  - allowed_paths
  - acceptance
  - verification
  - ownership
  - budget
  - resource_class
```

显式 workflow 或 bounded recovery 缺少 model-provided work units 时 admission fail closed。只有已经绑定 canonical state 的 resume 可以从该状态恢复 work units。

## Admission

```bash
python3 wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py \
  admit-route \
  --admission-contract <managed-admission.json> \
  --intent <intent.json> \
  --format json
```

`control-only`、`blocked` 和 Direct Execution 都是零 Managed-state 写入。只有
`contract-required|full-runtime` 可以初始化本 runtime 状态；通用 Session Store 的三次 archive
不参与 admission，也不能用于 resume。

## Runtime roots

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

`CONTEXT_ROOT` 只存摘要、handoff、manifest 和 artifact links。原始日志、trace、测试输出、截图、录屏、JSON dump 与二进制证据只进入 `ARTIFACT_ROOT`。

Task Context secure snapshot、CAS、Windows/POSIX 安全路径和 canonical current snapshot 的字段级合同，以 [Task Context](../wuyong-task-wizard/internal-modules/wuyong-task-context/README.md) 为唯一事实源。本 runtime 只保存兼容 binding，不复制状态机。

## Bounded recovery

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
threshold_semantics: advisory-recovery-signals
unknown_outcome_policy: reconcile-before-retry
```

达到 `10/3/2` 只生成 recovery signal：总结并在仍有新路径时继续、改变 hypothesis 并深入检查，或 replan / gather evidence。只有用户定义预算耗尽、未知的非幂等外部 outcome、production、payment、credential mutation 或不可逆外部操作才硬停；未 reconciliation 的 unknown outcome 仍禁止 replay。

实际预算只在 Managed admission 绑定：已绑定真实用户授权的预算采用 `user_explicit/hard_stop/budget_exhausted`，宿主安全默认采用 `host_safety_default/pause_replan/replan_required`。默认绑定时间由 runtime 内部读取真实 UTC；admission/CLI JSON 不接受调用方提供的 Host 时钟，未绑定授权的 caller envelope 降为宿主安全默认。恢复复用已物化 envelope，Direct Execution 不物化预算。

宿主有 fresh independent verifier 时使用它；没有时采用 self-review + targeted tests，不能仅因
缺少独立 verifier receipt 阻止普通本地 recovery。已知的本地非幂等失败进入重新规划；只有
outcome 未知且可能产生非幂等外部副作用时才要求 reconciliation/用户决定。

## Completion authority

Worker result、cache、checkpoint 或 loop stop 都不是完成证据。完成权属于 Verification Gate，必须绑定真实命令结果、Acceptance、Changed File、Scope compliance 与必要的独立 Review。

## References

- [Runtime contract](references/runtime-contract.md)
- [Bounded recovery](references/autonomous-recovery-v2.md)
- [Wizard integration](references/wizard-integration.md)
- [Runner contract](references/runner-contract.md)

## Verification

```bash
python3 scripts/run_workflow_runtime_selftest.py.source
python3 test/test_autonomous_loop_runtime.py
python3 test/test_autonomous_workflow_bridge.py
```
