---
name: wuyong-context-budgeter
description: 内部上下文预算和恢复加载控制器：恢复任务默认 minimal bootstrap，按 route / phase / verification need 生成 on-demand load plan，不加载 raw evidence、全量 task-kb、全部历史 run 或所有 skill 文档。
---

# Context Budgeter

## 优先入口

`wuyong-context-budgeter` 是 Wuyong Skill Cluster 的 internal support skill，不是公开入口，不新增 task wizard 主菜单项，也不要求用户选择这个 skill 名称。公开入口仍然只有 `$wuyong-task-wizard`。

## 定位

上下文预算和恢复加载控制器，让 wuyong-task-context 替代原生长对话 resume。

## 核心约束

- Lazy Load：只有当前 route / phase 需要时才读取本 module 的 `MODULE.md`、references 或 templates。
- Active Route Skills 只能列当前任务实际需要的 skill；`used` 必须有产物证据、runtime trace 或 evidence manifest 支撑。
- 未被当前 route 使用时，状态必须是 `conditional-pending` 或 `not-applicable`。
- 不记录、不移动、不复制 secret、cookie、token、password、private_key 或敏感材料。
- raw evidence、raw logs、trace、screenshot、terminal transcript 或二进制材料只能进入 ARTIFACT_ROOT；CONTEXT_ROOT 只写 Markdown summary、manifest 和 artifact links。
- 恢复任务默认 minimal bootstrap，不加载 raw evidence、不加载全量 task-kb、不加载全部历史 run、不加载所有 skill 文档。
- 如果 task-context 记录了 Session Renewal Gate handoff，恢复加载模式可升级为 `minimal+handoff`：在 minimal 文件集之外只加载 `session-renewal-handoff.md` 摘要，仍禁止加载 raw evidence、full task-kb、全部历史 run 或所有 skill 文档。
- Fresh Context Review 是 reviewer / closeout / worker result ingest 的默认加载模式：只加载 task_spec、approved_plan、diff_summary、changed_files、acceptance_matrix、validation_results、known_risks 和 evidence_links；不默认加载 full_chat_history、worker_reasoning、raw_logs_unless_needed 或 unreviewed_ai_longform。
- `TASK_CONTEXT_ROOT/shared-memory/hot.md` 是启动和 resume 默认加载项；`warm.md` 只能按 profile / route / phase 命中加载；`cold-manifest.json` 默认只读索引。
- `wuyong-task-wizard/internal-modules/wuyong-context-budgeter/scripts/context_load_plan.py` 是轻量运行期 helper，输出 `Context Load Plan`，字段包括 `hot_loaded`、`warm_loaded`、`cold_index_only`、`delayed_artifacts`、`forbidden_summary_items`、`recall_available`、`recall_required_before_final` 和 `risk_notes`。
- code review profile 对 `diff_patch` / `review_evidence` 强制原文召回；code-map profile 要保留调用链证据；knowledge-build profile 要保留 claim-source-map；project-specific profile 对业务链路、协议字段、采样链路和校准规则强制原文。
- `Context Load Plan` 不得加载 raw evidence body；只允许输出 artifact/source 链接和召回要求。

## 标准流程

1. 判断当前 route / phase 是否需要 `wuyong-context-budgeter`；不需要时标为 `conditional-pending` 或 `not-applicable`。
2. 若需要，先读取本文件和最小 references/templates。
3. 生成本 skill 的输出产物，并把产物链接写入 runtime trace 或 evidence manifest。
4. 若输出被用于 completed / verified / used / satisfied 声明，必须在 claim_evidence_map 中列证据。
5. 将产物交给 Verification Gate 做完成判定；仅 managed workflow、resume、publish 或显式 knowledge sync 路径按需进入 closeout-sync。
6. 对 wizard resume / preflight / playdown worker start，必须生成或等价展示 `Context Load Plan`。

## 按需读取

- `references/README.md`：文件索引。
- `templates/README.md`：输出模板索引。
- `load-modes.md`
- `resume-budget-policy.md`
- `on-demand-loading.md`
- `forbidden-loads.md`

- `templates/resume-load-plan-template.json`
- `templates/context-budget-report-template.md`


## 路由状态

- 默认状态：`conditional-pending`。
- 使用状态：只有当前阶段生成了本 skill 的产物，并在 runtime trace 或 evidence manifest 中有证据时，才能标记 `used`。
- 阻塞状态：缺少 roots、allowed paths、no-touch paths、任务编号、证据目录或用户授权时，标记 `blocked` 或 `needs_user_decision`。

## 交付与验证

- 输出必须写明 `pass / partial / blocked / unverified` 或对应 decision。
- 输出不得包含 raw evidence payload、trace payload、terminal transcript、screenshot payload 或 secret。
- 自检命令：`bash scripts/self-test.sh` 或 `pwsh -File scripts/self-test.ps1`。

## Control Plane Markers

- minimal bootstrap
- minimal+handoff
- resume_load_plan
- raw_evidence_loaded
- task_kb_full_loaded
- history_runs_loaded
- session-renewal-handoff
