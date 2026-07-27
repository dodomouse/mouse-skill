---
name: wuyong-codereview
description: Codex native 风险驱动 review：只在高影响变更强制独立审查，并保留可追溯 finding。
---

# wuyong-codereview

默认使用 Codex native review 能力。

## 强制独立 review 的条件

- 跨模块重构或大范围 diff；
- 公共接口、协议或持久化格式改变；
- 并发、资源生命周期、安全、认证或权限相关修改；
- 数据迁移；
- 准备发布/合并；
- 用户明确要求完整 review。

普通小修改不因流程完整性额外阻塞；实现者仍需检查 diff 和相关验证。

reviewer context 使用 fresh-minimal：任务目标、diff summary、changed files、acceptance、验证结果、风险与 evidence links。finding 必须说明影响链和证据，结论不足时标记 `INCONCLUSIVE`。raw logs 只在需要归档时进入 `ARTIFACT_ROOT`。

仅由 `wuyong-task-wizard` 在命中上述风险条件或用户明确要求时触发独立 Review。Review 意见必须先验证代码库事实，再决定接受、修改或反驳；Review 不能替代 Verification Gate，也不能扩大读取、写入、凭据、commit、push 或发布权限。

## Task/Scope Compliance

`scripts/task_scope_review.py` 是独立、确定性的 Task/Scope Compliance helper，只消费显式
task contract、slice contract、live Scope Guard audit、hunk semantic marker 和
verification audit。它不读取隐式 Git 状态、不调用网络或 Codex，也不重算 Scope Guard
授权事实。

每条 finding 直接输出稳定 `finding_type`。核心类型至少包括
`acceptance_missing`、`acceptance_partial`、`implementation_mismatch`、
`unrequested_behavior`、`unrequested_refactor`、
`unrequested_dependency_change`、`unrequested_build_or_config_change`、
`changed_file_without_acceptance_mapping` 和 `out_of_scope_change`。Acceptance
状态与 hunk 的 `marker` / `tags` 必须由调用方提供确定性证据；helper 不从自然语言
猜测实现语义。

`task_contract` 必须包含非空 `primary_goal`，以及至少一项带非空 `id`、`criterion`
和 `status` 的 Acceptance。仅有空对象、空 Acceptance 数组或不完整 Acceptance 时，
helper 必须输出 `task_contract_incomplete` 和 `INCONCLUSIVE`，不得产生
`compliant` 或根据不存在的 Acceptance 产生确定性 mapping finding；即使同时存在实际
Changed Files，task/scope 方向也只能是 `inconclusive`。独立 live Scope /
Verification finding 可以保留，但不能越过合同不完整结论。`not_applicable` 只有同时
提供明确 `reason` 与非空 `evidence` 才可接受；否则保持 `INCONCLUSIVE`。

实际 Changed File 的 file result 必须绑定 task contract 中存在的 Acceptance；声称
`mapped` 的 hunk 也必须绑定同一集合。`task_contract.out_of_scope` 作为仓库相对路径边界
或 glob 与实际 Changed Files 逐项比较。glob 方言固定为：`*`、`?` 和字符类只匹配单个
路径段，独立 `**` 匹配零个或多个路径段；绝对路径、盘符路径以及包含 `.` / `..` 段的
边界非法，并使合同保持 `INCONCLUSIVE`。若本可通过的审查缺少任一实际文件的 semantic
hunk 覆盖，则结果为 `INCONCLUSIVE`，不能以路径已授权推断文件内部没有无关修改。
`compliant` 还要求 live Scope audit 具有 `status=in_scope`、一致的 actual/claimed
Changed Files、`changed_file_claim_matches=true` 和覆盖每个实际文件的 `file_results`。
每个 file result 必须是 object，包含非空仓库相对 `file`、`status`、`reason` 和
`acceptance_id`；status/reason 必须是当前 Scope Guard 的合法配对，PASS 路径的每一行
都必须为 `in_scope`。缺字段或伪造枚举不能作为 live audit 通过证据。
空 `hunk_id`、空 `summary` 或 `mapped` 但 `authorized_path=false` 的 hunk 不计作覆盖；
`semantic_hunks` 中任一非 object、缺字段或错误类型项都会使结论保持
`INCONCLUSIVE`，不能被静默丢弃；字符串数组中的空白项不构成 evidence。

Task/Scope Compliance 与 global review 的关系固定为：

```yaml
relationship: independent
merge_policy: union_without_suppression
completion_authority: verification_gate
```

因此 Task/Scope Compliance 的 `compliant` 不能清空或降级 global review finding；
global review 的 clean 也不能覆盖 `non_compliant`、`inconclusive` 或
`waived_by_user`。允许文件内仍须按显式 hunk semantic marker 检查 Acceptance 映射，
防止 Path Allowed 被误当成 Task In Scope。结果 schema 位于
`templates/task-scope-review.schema.json`。

提供 `global_review_result` 时，helper 以 `combined_review` 保留两侧独立状态，并
确定性计算 `final_status`。任一侧失败时固定为 `fail` 且
`pass_eligible: false`；缺少另一方向时为 `not_evaluated`，不能伪装为合并通过。

```bash
bash wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/self-test.sh
python3 scripts/run_codereview_selftest.py
python3 scripts/run_task_compliance_review_selftest.py
```
