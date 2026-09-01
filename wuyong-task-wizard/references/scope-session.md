# Scope Session

只在写任务创建/更新 Scope Session、证明 required support、执行 final audit 或处理 closed Session 时加载。字段与状态机的唯一事实源是 `../internal-runtime/scope-lock/`。

- `task_scope_kernel` 固定目标、输出、用户 Acceptance、non-goals、用户约束和明确 `no_touch`，创建后不可修改；`derived_acceptance` 仅 append，不能替换用户验收。
- required support 必须有 Scope Runtime 验证的结构化 live source、命令证据或 fresh Graph IR edge；自由文本 rationale、stale Graph candidate 或文件其他位置的偶然引用不能单独证明关联性。
- 只绑定派生验收而没有用户 Acceptance 因果链的修改归类为 `unrelated_change`。scope pressure 与 contraction review 只是零确认 advisory。
- Session 只在用户验收有真实 PASS evidence、Verification 为 `pass` 且 Scope 无 blocker 时关闭。证据不足时转 verify；真实失败只允许在同一 Kernel 内按失败证据修复并重验。
- closed Session 拒绝后续 update/audit；新发现只能 append 到 `follow_up_findings`，不能重开或扩大已完成任务。
- `diagnose-session` 只读区分 `active|stale|closed|legacy|corrupt|foreign-task|same-task-resume`，不删除、重开或静默迁移；legacy 仅在后续显式 load 时升级，只有与当前仓库匹配且仍存活的 write lease 才阻断新任务。
- `create-session --workspace-root <existing-directory>` 自动选择证据模式：有可验证 HEAD 的 Git worktree 使用 Git-native HEAD/branch/status/diff；普通目录和 unborn-HEAD worktree 使用确定性递归文件系统基线/diff。存在 Git metadata 但无法验证 worktree 根时 fail closed。`--repository-root` 是行为相同的向后兼容别名。
- 文件系统模式检测文件与目录（含空目录）的新增/修改/删除及权限位，也检测符号链接目标变化。基线保留所有目录 state+mode；非空目录增删已有 changed descendant 时抑制重复父目录 diff，空目录增删、目录 chmod/type change 仍报告目录路径。它没有 staged/ignored/commit/HEAD/branch 或 rename 语义；重命名为 delete+add，符号链接外部内容不跟随。它递归观测普通 cache/build/tmp/node_modules，仅剪枝 Runtime 自有的工作区顶层 `codex_context`/`codex_artifact`（显式硬边界相交时仍扫描）。`.git`/`.hg`/`.svn` 元数据始终剪枝；若 `no_touch`/excluded 要求观测它们，基线 fail closed。单一 NFD 路径投影为 NFC；规范化冲突或其他无法无歧义表示的物理路径 fail closed。VCS/runtime 识别遵循实际大小写语义。
- Filesystem 模式对全工作区的 FIFO/socket/device 等特殊节点 fail closed。Git 普通 actual diff 只承诺 Git 可枚举实体；显式 `no_touch`/excluded hard boundary 另做有界物理特殊节点扫描，命中时 fail closed。
