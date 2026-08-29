# Wizard Integration

`wuyong-task-wizard` 是任务生命周期入口。Workflow Runtime 仅在 Wizard 已确认需要项目级持久化、跨会话恢复、bounded recovery，或多个需要正式 ownership、持续写入与恢复协调的 work units 后进入 admission。

每次 Wizard 激活都先创建独立的最近三次 bounded Session Store archive；它不触发本 runtime。
临时多 Agent 本身同样不进入 admission，不创建 task id、Task Context 或 Workflow state；宿主无
delegation 时显式回退单 Agent。整个 task tree 同时最多 5 个 agents（含 Main），Direct、Managed、
verification 与 nested spawn 共用剩余 4 个 slots。

## Admission

```bash
python3 wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py \
  admit-route \
  --admission-contract <managed-admission.json> \
  --intent <intent.json> \
  --format json
```

Bridge 只做三件事：

- 校验 admission 的路径、Policy、Verification 边界；
- 校验模型提供的 work-unit dependencies、allowed paths、acceptance、verification、ownership 与 budget；
- 返回 `control-only|contract-required|full-runtime|blocked`，不执行任务、不生成 work units、不创建 Artifact。

显式 workflow 或 bounded recovery 缺少 work units 时 fail closed。只有已经绑定 canonical state 的 resume 可以从该状态恢复 work units。

## Persistence boundary

只有 `contract-required|full-runtime` 可以调用 Workflow Orchestrator 初始化 project-local Managed
state。Direct Execution、`control-only` 和 `blocked` 都保持零 Managed-state 写入；其通用
`wizard-sessions` archive 由 Wizard 自己持有，不进入 Task Context 或恢复选择。

Task Context 的 secure snapshot、CAS、Windows/POSIX 路径安全和 canonical current snapshot 合同以 [Task Context](../../wuyong-task-wizard/internal-modules/wuyong-task-context/README.md) 为唯一事实源。本 runtime 只通过 checkpoint binding 接口衔接，不复制字段级合同。

## Decision trace

Decision Graph 不是 admission 参与者。只有 route 已是 Managed、canonical workflow state 已提交，且
Wizard 判断存在实质工程 Decision 时，host 才在 Runtime 状态锁释放后调用
`internal-runtime/decision-graph/managed_integration.py`；无实质 Decision 时不创建记录或投影。

推荐衔接顺序：

1. Workflow Runtime 或其他 canonical owner 完成自身提交；
2. host 重读 canonical workflow revision；
3. managed adapter 派生 workflow/run 作用域的 Task 与 WorkUnit 引用，并一次性记录 Decision 关系；
4. WorkUnit result 与 Artifact Provenance manifest 落地后，adapter 派生验证执行对象并交给 Verification Gate；
5. Gate 生成自有的验证上下文与单项验收收据后，adapter 再把 Artifact 与 Verification 关系增量同步到图；
6. precedent、impact 与 trace 只读既有记录，不修改 Workflow、Artifact 或 Verification 状态。

需要跨进程恢复时，Managed Decision Graph adapter 在 Workflow 状态锁内重新确认 revision，调用
Verification Gate owner API 生成并安全写入固定 `verification-results/` 目录，再以 Runtime 现有 CAS
更新 `artifact_links`。收据已写但后续图或链接提交失败时，文件只是可重新校验的不可变记录；后续显式
sync 会有界发现并补齐。Runtime 不增加验证状态字段、回调注册表或第二套恢复流程。

Runtime 不反向导入 Wizard adapter，也不在 assignment/result/reconciliation 的 CAS 临界区内执行图
写入。字段级图合同以 Decision Graph schema/runtime 为唯一事实源。

## Resume

`$wuyong-task-resume` 只读校验当前工程 canonical snapshot，然后回到 Wizard admission。它不是第二套状态机，也不创建新的生命周期。

完成权始终属于 Verification Gate；worker result、checkpoint、cache 或 bounded-loop stop 都不能声明完成。
