# Legacy Input Normalization

本文件只描述输入兼容，不提供外部执行能力。

## Superpowers

当用户输入“使用 Superpowers”或旧 `superpowers:*` 调用时，Wizard 返回：

```yaml
legacy_request: superpowers
normalized_to: wizard-strict-execution
external_provider_called: false
legacy_notice: Superpowers 支持已移除，本任务使用 Wizard 内建的严格工程规则执行。
```

之后继续使用 Wizard 内建的 Bug、Test、Review、Delegation、Git Boundary 和 Verification Gate 规则。该输入不会触发安装、检测、信任校验、外部调用或 fallback。

否定输入（例如“不要使用 Superpowers”）不创建 legacy request。

## Removed Supervisor Flags

`-s|--supervisor` 仅保留解析兼容：

```yaml
supervisor_compatibility_status: blocked-control-plane-removed
worker_mode_required: false
worker_cohort_required: false
solo_execution_allowed: true
```

普通任务继续使用 Direct Execution。只有用户明确把真实并行能力设为硬前提且宿主确实不具备该能力时，任务才阻断。
