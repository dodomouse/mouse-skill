---
name: wuyong-verification-orchestrator
description: 内部统一验收矩阵和完成判定器：把 acceptance criteria 映射到 test / lint / typecheck / build / manual / artifact / static-review，并输出 completion_decision。
---

# Verification Orchestrator

## 优先入口

`wuyong-verification-orchestrator` 是 Wuyong Skill Cluster 的 internal support skill，不是公开入口，不新增 task wizard 主菜单项，也不要求用户选择这个 skill 名称。公开入口仍然只有 `$wuyong-task-wizard`。

## 定位

统一验收矩阵和完成判定器，避免只靠自然语言声明 done。
verification 不等于只跑测试；它必须把 acceptance criteria 映射到 test、lint、typecheck、build、manual、artifact、static-review 或 profile-specific evidence，并明确 gaps。

## 核心约束

- Lazy Load：只有当前 route / phase 需要时才读取本 skill 的 `SKILL.md`、references 或 templates。
- Active Route Skills 只能列当前任务实际需要的 skill；`used` 必须有产物证据、runtime trace 或 evidence manifest 支撑。
- 未被当前 route 使用时，状态必须是 `conditional-pending` 或 `not-applicable`。
- 不记录、不移动、不复制 secret、cookie、token、password、private_key 或敏感材料。
- raw evidence、raw logs、trace、screenshot、terminal transcript 或二进制材料只能进入 ARTIFACT_ROOT；CONTEXT_ROOT 只写 Markdown summary、manifest 和 artifact links。
- 恢复任务默认 minimal bootstrap，不加载 raw evidence、不加载全量 task-kb、不加载全部历史 run、不加载所有 skill 文档。
- 实现前必须检查 Test Oracle Contract：feature 至少有 acceptance criteria，bugfix 至少有 regression case，security / auth / parser / migration 默认需要 negative cases。`implementation_started=true` 且 oracle 缺失时只能 `partial` / `blocked`。
- 用户明确 waiver 可标记 `waived_by_user`，但 completion_decision 必须披露 waived scope，不得把 waived 写成 verified / pass。
- 完成声明前必须选择 verification profile，或说明为什么使用等价 profile。没有 profile 说明时，completion_decision 最高只能是 `not_verified`。
- 没有 Evidence Matrix 或等价 claim-to-evidence 映射，不得声称 `completed`。

## 标准流程

1. 判断当前 route / phase 是否需要 `wuyong-verification-orchestrator`；不需要时标为 `conditional-pending` 或 `not-applicable`。
2. 若需要，先读取本文件和最小 references/templates。
3. 先输出或读取 `scripts/test_oracle_contract.py` 的 oracle gate 结果，再生成 verification plan、acceptance_matrix 和 completion_decision。
4. 选择 `verification-profiles.md` 中的 profile，或写明等价 profile、适用原因和证据类型。
5. 生成 Evidence Matrix，把每个 claim / acceptance criterion 连接到实际 evidence artifact、result 和 gap。
6. 生成本 skill 的输出产物，并把产物链接写入 runtime trace 或 evidence manifest。
7. 若输出被用于 completed / verified / used / satisfied 声明，必须在 claim_evidence_map 中列证据。
8. closeout 前让 verification-orchestrator 或 closeout-sync 读取本 skill 产物做完成判定。

## 按需读取

- `references/README.md`：文件索引。
- `templates/README.md`：输出模板索引。
- `acceptance-matrix.md`
- `verification-methods.md`
- `completion-decision-policy.md`
- `smoke-vs-real-validation.md`
- `verification-profiles.md`

- `templates/verification-plan-template.md`
- `templates/acceptance-matrix-template.json`
- `templates/completion-decision-template.md`
- `templates/verification-report-template.md`
- `templates/evidence-matrix-template.md`


## 路由状态

- 默认状态：`conditional-pending`。
- 使用状态：只有当前阶段生成了本 skill 的产物，并在 runtime trace 或 evidence manifest 中有证据时，才能标记 `used`。
- 阻塞状态：缺少 roots、allowed paths、no-touch paths、任务编号、证据目录或用户授权时，标记 `blocked` 或 `needs_user_decision`。

## 交付与验证

- 输出必须写明 `pass / partial / blocked / unverified` 或对应 decision。
- Verification Report 必须强制区分 acceptance criteria、verification method、evidence artifact、result、gaps 和 completion_decision。
- 输出不得包含 raw evidence payload、trace payload、terminal transcript、screenshot payload 或 secret。
- 自检命令：`bash scripts/self-test.sh` 或 `pwsh -File scripts/self-test.ps1`。

## Control Plane Markers

- Verification Gate
- acceptance_matrix
- completion_decision
- pass | partial | blocked | unverified
