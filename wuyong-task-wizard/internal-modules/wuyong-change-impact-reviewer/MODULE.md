---
name: wuyong-change-impact-reviewer
description: 内部变更影响分析和 diff 审查器：检查改动是否最小、是否对应需求、是否越权、是否破坏接口，以及是否需要补测或回滚。
---

# Change Impact Reviewer

## 优先入口

`wuyong-change-impact-reviewer` 是 Wuyong Skill Cluster 的 internal support skill，不是公开入口，不新增 task wizard 主菜单项，也不要求用户选择这个 skill 名称。公开入口仍然只有 `$wuyong-task-wizard`。

## 定位

变更影响分析和 diff 审查器。
输出采用 code-review stance：发现问题优先，按严重度排序；不做泛泛表扬，不把风格偏好写成严重问题。

## 核心约束

- Lazy Load：只有当前 route / phase 需要时才读取本 skill 的 `SKILL.md`、references 或 templates。
- Active Route Skills 只能列当前任务实际需要的 skill；`used` 必须有产物证据、runtime trace 或 evidence manifest 支撑。
- 未被当前 route 使用时，状态必须是 `conditional-pending` 或 `not-applicable`。
- 不记录、不移动、不复制 secret、cookie、token、password、private_key 或敏感材料。
- raw evidence、raw logs、trace、screenshot、terminal transcript 或二进制材料只能进入 ARTIFACT_ROOT；CONTEXT_ROOT 只写 Markdown summary、manifest 和 artifact links。
- 恢复任务默认 minimal bootstrap，不加载 raw evidence、不加载全量 task-kb、不加载全部历史 run、不加载所有 skill 文档。
- 有 diff 时必须运行 Security Review Trigger。变更命中 auth、authorization、session、cookie、token、password、api_key、secret、sanitizer、html_escape、xss、csrf、cors、crypto、parser、regex_security、permission、rbac、role、admin、webhook、oauth 或 jwt 时，输出 `security_review_decision: security_review_required` 并要求 `security-review` / `negative-test-review` / `change-impact-review`。
- 新增 secret/token/cookie/password/private_key 输出或持久化行为默认 `blocked`，不能通过普通 Change Impact Report 降级。
- 有 diff 时必须检查正确性、安全性、兼容性、可维护性和测试缺口。
- 没有发现问题时必须明确写“没有发现阻断性问题”或等价结论，并列出剩余测试缺口 / residual risk。

## 标准流程

1. 判断当前 route / phase 是否需要 `wuyong-change-impact-reviewer`；不需要时标为 `conditional-pending` 或 `not-applicable`。
2. 若需要，先读取本文件和最小 references/templates。
3. 生成本 skill 的输出产物，并把产物链接写入 runtime trace 或 evidence manifest。
4. 使用 Findings 表记录 severity、file_line、issue、evidence、fix_suggestion 和 test_gap；非问题写入 Non-findings。
5. 对 diff_text、changed_files、changed_symbols 和 declared_intent 执行 `scripts/security_review_trigger.py`；未解决的 `security_review_required` 不能声明 completed。
6. 若输出被用于 completed / verified / used / satisfied 声明，必须在 claim_evidence_map 中列证据。
7. closeout 前让 verification-orchestrator 或 closeout-sync 读取本 skill 产物做完成判定。

## 按需读取

- `references/README.md`：文件索引。
- `templates/README.md`：输出模板索引。
- `diff-review-policy.md`
- `unrelated-change-detection.md`
- `rollback-policy.md`

- `templates/change-impact-report-template.md`
- `templates/rollback-plan-template.md`
- `templates/code-review-findings-template.md`


## 路由状态

- 默认状态：`conditional-pending`。
- 使用状态：只有当前阶段生成了本 skill 的产物，并在 runtime trace 或 evidence manifest 中有证据时，才能标记 `used`。
- 阻塞状态：缺少 roots、allowed paths、no-touch paths、任务编号、证据目录或用户授权时，标记 `blocked` 或 `needs_user_decision`。

## 交付与验证

- 输出必须写明 `pass / partial / blocked / unverified` 或对应 decision。
- Review output 必须包含 Findings、Non-findings、Required verification 和 Rollback / follow-up。
- 输出不得包含 raw evidence payload、trace payload、terminal transcript、screenshot payload 或 secret。
- 自检命令：`bash scripts/self-test.sh` 或 `pwsh -File scripts/self-test.ps1`。

## Control Plane Markers

- Change Impact Report
- Diff Purpose Map
- Rollback Plan
- Review Recommendation
