# Managed Workflow admission

本文件只在显式 workflow/bounded recovery/persistence、跨会话恢复，或多个需要正式 ownership、持续写入与恢复协调的 work units 触发 admission 时加载。

Direct Execution 是默认路径。每次激活必建、仅保留最近三组的 Wizard Session Store 是 bounded
execution archive，不提供 resume、task id、workflow state、lease 或正式 ownership，因此不构成
Managed admission 信号。临时宿主委派及其数量同样不是 admission 信号：即使存在多个 temporary
readonly helper，只要不需要跨会话恢复、持久 ownership 或长期协调状态，仍保持 Direct Execution。
重复失败、无进展和迭代次数触发 re-plan，不是普通本地可逆工作的固定停止门。

该通用 archive 固定使用当前工作目录的 `codex_context/wizard-sessions` 与
`codex_artifact/wizard-sessions`；Managed roots 仍由准入后的 canonical runtime 独立解释。

只有 admission 返回 `contract-required|full-runtime` 后才在已有 project-local roots 中创建 Managed
Task Context / workflow state。CAS、lease、work-unit state、path conflict、worker identity、failure
fingerprint、unknown outcome、artifact links 和 recovery 字段只在 Workflow Runtime 与 Task Context
canonical contracts 维护；Session Store 的 bounded summary/manifest 不具备这些字段或恢复权限。

Decision trace 不是 Managed admission 的前置条件，也不扩大 admission。只有 canonical workflow state
已经创建后，实质工程 Decision 才触发按需记录；无实质 Decision 时保持 no-op。明确的 precedent、
impact 或 trace 请求只能读取已存在的 Managed Workflow 记录。激活和查询细则见
[`decision-trace.md`](./decision-trace.md)。

恢复别名只有 `$wuyong-task-resume [<task_id>]`；它只读校验 canonical snapshot、确定性选择 candidate、reconcile workspace 后返回 Wizard 生命周期，不建立第二套状态机。
