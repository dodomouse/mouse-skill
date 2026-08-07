# Wizard Integration

`wuyong-task-wizard` 是任务生命周期入口。Workflow Runtime 仅在 Wizard 已确认需要项目级持久化、跨会话恢复、bounded recovery，或多个必须协调的真实 work units 后进入 admission。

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
