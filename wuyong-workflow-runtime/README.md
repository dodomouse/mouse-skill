# wuyong-workflow-runtime

当前版本：`3.0`。

这是 Wizard 按需使用的 Managed Workflow 确定性运行时，不是独立任务入口。普通 Direct Execution 不加载本 runtime，不创建 task id、`codex_context`、`codex_artifact` 或 workflow state。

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

`control-only`、`blocked` 和 Direct Execution 都是零持久化。只有 `contract-required|full-runtime` 可以初始化运行状态。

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
unknown_outcome_policy: reconcile-before-retry
```

达到任一阈值、预算耗尽或 outcome 未 reconciliation 时停止，不能把 `partial|blocked|unverified` 写成 `pass`。

## Completion authority

Worker result、cache、checkpoint 或 loop stop 都不是完成证据。完成权属于 Verification Gate，必须绑定真实命令结果、Acceptance、Changed File、Scope compliance 与必要的独立 Review。

## References

- [Runtime contract](references/runtime-contract.md)
- [Bounded recovery](references/autonomous-recovery-v2.md)
- [Wizard integration](references/wizard-integration.md)
- [Runner contract](references/runner-contract.md)

## Verification

```bash
python3 scripts/run_workflow_runtime_selftest.py
python3 test/test_autonomous_loop_runtime.py
python3 test/test_autonomous_workflow_bridge.py
```
