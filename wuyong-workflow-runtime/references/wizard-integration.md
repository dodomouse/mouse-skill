# Wizard Integration

`wuyong-task-wizard` 是任务生命周期入口。Workflow Runtime 仅在 Wizard 已确认需要项目级持久化、跨会话恢复、bounded recovery，或多个需要正式 ownership、持续写入与恢复协调的 work units 后进入 admission。

每次 Wizard 激活都必须使用 Host-native multi-agent；普通 Direct Execution 在 initial scope 后至少请求一个安全 helper。临时多 Agent 本身不进入 admission，不创建 task id、Task Context、`codex_context`、`codex_artifact` 或 Workflow state；宿主无 delegation 时显式回退单 Agent。整个 task tree 同时最多 5 个 agents（含 Main），Direct、Managed、verification 与 nested spawn 共用剩余 4 个 slots。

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

只有 `contract-required|full-runtime` 可以调用 Workflow Orchestrator 初始化 project-local state。Direct Execution、`control-only` 和 `blocked` 都保持零持久化。

Task Context 的 secure snapshot、CAS、Windows/POSIX 路径安全和 canonical current snapshot 合同以 [Task Context](../../wuyong-task-wizard/internal-modules/wuyong-task-context/README.md) 为唯一事实源。本 runtime 只通过 checkpoint binding 接口衔接，不复制字段级合同。

## Resume

`$wuyong-task-resume` 只读校验当前工程 canonical snapshot，然后回到 Wizard admission。它不是第二套状态机，也不创建新的生命周期。

完成权始终属于 Verification Gate；worker result、checkpoint、cache 或 bounded-loop stop 都不能声明完成。
