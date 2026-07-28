---
name: wuyong-policy-enforcer
description: 内部统一权限闸门：在写文件、shell、git、browser、tmux、knowledge write、context write、task takeover 或 lease takeover 前输出 allow / block / needs_user_decision。
---

# Policy Enforcer

## 优先入口

`wuyong-policy-enforcer` 是 Wuyong Skill Cluster 的 internal support skill，不是公开入口，不新增 task wizard 主菜单项，也不要求用户选择这个 skill 名称。公开入口仍然只有 `$wuyong-task-wizard`。

## 定位

统一风险边界。普通 repo-scoped 工程请求使用隐式 `allow`，只有高风险边界才向用户显示 `needs_user_decision|block`。

## 核心约束

- Lazy Load：只有当前 route / phase 需要时才读取本 module 的 `MODULE.md`、references 或 templates。
- 用户使用“修改、修复、实现、开发、重构、优化、更新、删除冗余代码、补充测试、改造”等工程动词时，只授权当前目标仓库内完成该明确目标所不可缺少的最小读取、写入和验证。该授权不包括相邻修复、清理/格式化、依赖/构建/CI/文档/发布、未来抽象或无法映射 Acceptance 的修改。所有写入必须通过真实 Git Scope Baseline、写入前文件授权和实际 Diff Audit；模型声明 `required_support` 不构成授权。
- 普通允许决策可仅内部记录：`decision=allow`、`authorization_source=explicit-user-engineering-request`、`scope=current-repository-minimum-required-only`。
- 只有仓库外写入、凭据/系统配置、生产、不可逆迁移、大规模数据删除、付费服务、目标仓库不明、业务冲突或未授权发布动作需要用户决策。force push 和创建 PR 始终 block。
- 用户已明确 commit/push 时，该原始指令就是对应动作授权；仍需 Verification、范围与 no-force-push 检查，但不重复询问同一意图。
- 新分支只能由用户当前指令显式授权；宿主仅在原始指令已明确要求创建时注入 `branch-creation-authorized`。缺少该 token 时创建分支必须 `block`，不得返回 `needs_user_decision`，也不得在问题、安全替代、建议或提示中明示、暗示、咨询创建或命名新分支。
- Active Route Skills 只能列当前任务实际需要的 skill；`used` 必须有产物证据、runtime trace 或 evidence manifest 支撑。
- 未被当前 route 使用时，状态必须是 `conditional-pending` 或 `not-applicable`。
- 不记录、不移动、不复制 secret、cookie、token、password、private_key 或敏感材料。
- raw evidence、raw logs、trace、screenshot、terminal transcript 或二进制材料只能进入 ARTIFACT_ROOT；CONTEXT_ROOT 只写 Markdown summary、manifest 和 artifact links。
- 恢复任务默认 minimal bootstrap，不加载 raw evidence、不加载全量 task-kb、不加载全部历史 run、不加载所有 skill 文档。
- browser / Computer Use / GUI 自动化默认只允许左键普通点击；右键、secondary click、`perform_secondary_action`、context menu 和桌面热键默认阻断，不得用泛化 `desktop-input-authorized` 放行。普通非中断桌面输入必须有当前用户明确要求，并通过 Policy Decision 记录 `desktop-input-authorized:<exact-input>`；`Ctrl+T` / transcript overlay、`Ctrl+C` / `Ctrl+D` / `Ctrl+Z`、`SIGINT`、`CTRL_BREAK_EVENT`、`tmux send-keys` 控制键和进程终止信号必须 block。
- careful_mode active 时，destructive、credential、production、database、external network/write、git reset/clean/push 或安全敏感动作必须 `needs_user_decision`；force push 仍然 `block`。
- freeze_mode active 时，范围外写入、状态改变、交互控制和未经授权的观察必须 `block`；only inspect / takeover readonly 不得被自动升级为写入授权。

## 标准流程

1. 判断当前 route / phase 是否需要 `wuyong-policy-enforcer`；不需要时标为 `conditional-pending` 或 `not-applicable`。
2. 若需要，先读取本文件和最小 references/templates。
3. 检查是否处于 careful_mode 或 freeze_mode，并把 mode 写入 Policy Decision。
4. 生成本 skill 的输出产物，并把产物链接写入 runtime trace 或 evidence manifest。
5. 若输出被用于 completed / verified / used / satisfied 声明，必须在 claim_evidence_map 中列证据。
6. 将产物交给 Verification Gate 做完成判定；仅 managed workflow、resume、publish 或显式 knowledge sync 路径按需进入 closeout-sync。

## 按需读取

- `references/README.md`：文件索引。
- `templates/README.md`：输出模板索引。
- `action-taxonomy.md`
- `path-policy.md`
- `git-policy.md`
- `shell-policy.md`
- `browser-tmux-policy.md`
- `knowledge-write-policy.md`
- `careful-freeze-modes.md`

- `templates/policy-decision-template.md`
- `templates/decision-request-template.md`


## 路由状态

- 默认状态：`conditional-pending`。
- 使用状态：只有当前阶段生成了本 skill 的产物，并在 runtime trace 或 evidence manifest 中有证据时，才能标记 `used`。
- 阻塞状态：只有必要 root/边界确实缺失且继续会产生高风险时，标记 `blocked` 或 `needs_user_decision`；普通 Direct Execution 不因缺少任务编号、context/artifact 目录或完整合同而阻断。

## 交付与验证

- 输出必须写明 `pass / partial / blocked / unverified` 或对应 decision。
- 输出不得包含 raw evidence payload、trace payload、terminal transcript、screenshot payload 或 secret。
- 自检命令：`bash scripts/self-test.sh` 或 `pwsh -File scripts/self-test.ps1`。

## Control Plane Markers

- Policy Decision
- allow / block / needs_user_decision
- allowed paths
- no-touch paths
- unauthorized_write_risk
- careful_mode
- freeze_mode
