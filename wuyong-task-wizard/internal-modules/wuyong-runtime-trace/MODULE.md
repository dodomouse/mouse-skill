---
name: wuyong-runtime-trace
description: 内部运行时可观测性能力：记录 tools、commands、file reads/writes、agent evidence、route skill evidence、policy decisions、verification evidence 和 claim evidence map，但不记录 raw payload 或 secret。
---

# Runtime Trace

## 优先入口

`wuyong-runtime-trace` 是 Wuyong Skill Cluster 的 internal support skill，不是公开入口，不新增 task wizard 主菜单项，也不要求用户选择这个 skill 名称。公开入口仍然只有 `$wuyong-task-wizard`。

## 定位

运行时可观测性 / 事实记录器，记录 Codex 实际做了什么，而不是只相信最终回答。
Runtime trace 可记录 compact skill usage ledger summary，用于后续判断 skill 是否真的有效、是否误触发或漏触发；它不记录 raw payload，只链接 evidence artifact。

## 核心约束

- Lazy Load：只有当前 route / phase 需要时才读取本 module 的 `MODULE.md`、references 或 templates。
- Active Route Skills 只能列当前任务实际需要的 skill；`used` 必须有产物证据、runtime trace 或 evidence manifest 支撑。
- 未被当前 route 使用时，状态必须是 `conditional-pending` 或 `not-applicable`。
- 不记录、不移动、不复制 secret、cookie、token、password、private_key 或敏感材料。
- raw evidence、raw logs、trace、screenshot、terminal transcript 或二进制材料只能进入 ARTIFACT_ROOT；CONTEXT_ROOT 只写 Markdown summary、manifest 和 artifact links。
- 恢复任务默认 minimal bootstrap，不加载 raw evidence、不加载全量 task-kb、不加载全部历史 run、不加载所有 skill 文档。
- skill usage ledger 只能记录 date、task_no、run_id、route、skill、triggered、trigger_source、result、evidence link、new_gotcha、false_positive 和 missed_trigger；不得记录完整 prompt、全文、raw transcript 或 secret。

## 标准流程

1. 判断当前 route / phase 是否需要 `wuyong-runtime-trace`；不需要时标为 `conditional-pending` 或 `not-applicable`。
2. 若需要，先读取本文件和最小 references/templates。
3. 生成本 skill 的输出产物，并把产物链接写入 runtime trace 或 evidence manifest。
4. 如当前任务涉及 skill routing / governance / trigger eval，补充 Skill Usage Ledger summary。
5. 若输出被用于 completed / verified / used / satisfied 声明，必须在 claim_evidence_map 中列证据。
6. 将产物交给 Verification Gate 做完成判定；仅 managed workflow、resume、publish 或显式 knowledge sync 路径按需进入 closeout-sync。

## 按需读取

- `references/README.md`：文件索引。
- `templates/README.md`：输出模板索引。
- `trace-schema.md`
- `claim-evidence-map.md`
- `runtime-event-policy.md`

- `templates/runtime-trace-template.json`
- `templates/claim-evidence-map-template.md`
- `templates/runtime-trace-summary-template.md`
- `templates/skill-usage-ledger-template.md`


## 路由状态

- 默认状态：`conditional-pending`。
- 使用状态：只有当前阶段生成了本 skill 的产物，并在 runtime trace 或 evidence manifest 中有证据时，才能标记 `used`。
- 阻塞状态：缺少 roots、allowed paths、no-touch paths、任务编号、证据目录或用户授权时，标记 `blocked` 或 `needs_user_decision`。

## 交付与验证

- 输出必须写明 `pass / partial / blocked / unverified` 或对应 decision。
- 输出不得包含 raw evidence payload、trace payload、terminal transcript、screenshot payload 或 secret。
- 自检命令：`bash scripts/self-test.sh` 或 `pwsh -File scripts/self-test.ps1`。

## Control Plane Markers

- runtime trace
- claim_evidence_map
- tools_used
- commands_run
- route_skill_evidence
- verification_evidence
- skill_usage_ledger
