---
name: wuyong-policy-enforcer
description: 内部统一权限闸门：在写文件、shell、git、browser、tmux、knowledge write、context write、task takeover 或 lease takeover 前输出 allow / block / needs_user_decision。
---

# Policy Enforcer

## 优先入口

`wuyong-policy-enforcer` 是 Wuyong Skill Cluster 的 internal support skill，不是公开入口，不新增 task wizard 主菜单项，也不要求用户选择这个 skill 名称。公开入口仍然只有 `$wuyong-task-wizard`。

## 定位

统一权限闸门。所有高风险动作前输出 allow / block / needs_user_decision。

## 核心约束

- Lazy Load：只有当前 route / phase 需要时才读取本 skill 的 `SKILL.md`、references 或 templates。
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
6. closeout 前让 verification-orchestrator 或 closeout-sync 读取本 skill 产物做完成判定。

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
- 阻塞状态：缺少 roots、allowed paths、no-touch paths、任务编号、证据目录或用户授权时，标记 `blocked` 或 `needs_user_decision`。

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
