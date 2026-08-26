# Scope Session

只在写任务创建/更新 Scope Session、证明 required support、执行 final audit 或处理 closed Session 时加载。字段与状态机的唯一事实源是 `../internal-runtime/scope-lock/`。

- `task_scope_kernel` 固定目标、输出、用户 Acceptance、non-goals、用户约束和明确 `no_touch`，创建后不可修改；`derived_acceptance` 仅 append，不能替换用户验收。
- required support 必须有 Scope Runtime 验证的结构化 live source、命令证据或 fresh Graph IR edge；自由文本 rationale、stale Graph candidate 或文件其他位置的偶然引用不能单独证明关联性。
- 只绑定派生验收而没有用户 Acceptance 因果链的修改归类为 `unrelated_change`。scope pressure 与 contraction review 只是零确认 advisory。
- Session 只在用户验收有真实 PASS evidence、Verification 为 `pass` 且 Scope 无 blocker 时关闭。证据不足时转 verify；真实失败只允许在同一 Kernel 内按失败证据修复并重验。
- closed Session 拒绝后续 update/audit；新发现只能 append 到 `follow_up_findings`，不能重开或扩大已完成任务。
- `diagnose-session` 只读区分 `active|stale|closed|legacy|corrupt|foreign-task|same-task-resume`，不删除、重开或静默迁移；legacy 仅在后续显式 load 时升级，只有与当前仓库匹配且仍存活的 write lease 才阻断新任务。
