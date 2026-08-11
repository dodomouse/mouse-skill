# Review readiness and data contract

## Coverage matrix

字段固定为 `definition`、`domain_model`、`business_rules`、`standards`、`inputs_outputs`、`failure_modes`、`edge_cases`、`compatibility`、`testing`、`industry_reference`。适用维度的 score 为 `0 missing | 1 basic/candidate | 2 review-usable evidence-backed`；适用性另存 `applicable|not_applicable|unknown`，不得把 N/A 编成高分。

- L0：只有名称，无可靠解释。
- L1：definition、terminology、basic purpose，可帮助理解命名。
- L2：definition/domain model/basic flow/important I/O/main standard/major concepts，可帮助理解实现。
- L3：Definition、Domain Model、Business Rules、Invariants、Standards、I/O、Failure Modes、Edge Cases、Compatibility、Testing/Acceptance 均有 review-usable knowledge；适用维度总体至少 80%，且 business_rules、failure_modes、edge_cases、testing 均为 2，无 critical gap、refresh-required evidence 和 unresolved critical conflict。`industry_reference` 是可选背景，缺少它不单独阻止 L3。
- L4：只对关键标准、协议或高风险复杂 Domain授予。除 L3 外，还必须通过 expert gate：规范/法律规则有当前 Tier A；关键非规范规则有独立佐证或明确单源风险；覆盖历史/当前版本及 temporal supersession；完成差异、互操作/vendor boundary 分析；critical conflicts 已解决；acceptance 能审查正常、失败、边界、兼容和版本迁移。十维分数全为 2 本身不授予 L4。

若关键维度缺失，记录 unresolved critical knowledge gap 且 `review_ready=false`，不得用高总分绕过。`data/coverage.json` 保存 topic 逐维分数、target/current level、overall percent、critical gaps/conflicts 和 metrics。

### N/A applicability audit

`not_applicable` 仅在领域证据证明该维度对 Topic 不存在时使用，并保存 `rationale`、`claim_refs`、`source_refs`、`assessed_at` 和 `reopen_conditions`。它从 coverage 分母排除，但不贡献分数。`unknown`、没搜到资料、产品当前未实现或测试缺失都不是 N/A。critical 维度标 N/A 还必须说明对应规则/失败/边界/验收为何不会改变 Review 决策；证据不足时保持 gap。validator 必须从适用维度重算 percent，拒绝调用方直接给出的不一致总分。

## Fact files

默认数据层：

```text
data/research-topics.jsonl
data/sources.jsonl
data/claims.jsonl
data/entities.jsonl
data/relationships.jsonl
data/business-map-links.jsonl
data/business-rules.jsonl
data/invariants.jsonl
data/failure-modes.jsonl
data/edge-cases.jsonl
data/acceptance-rules.jsonl
data/conflicts.jsonl
data/manual-notes.jsonl
data/coverage.json
graph/graph-ir.json
```

Source id、claim topic_id/source_ids、knowledge claim/source refs、relationship endpoints、conflict/supersession refs、Business Map node refs 必须 closure。verified claim 不得引用缺失 source 或 Topic。typed fact、Coverage、Review Pack、Graph 与 HTML 必须使用同一 fact snapshot；任一 projection 出现不存在的 claim/topic/source 或遗漏 authoritative gap 都是 validation failure。Graph 使用 `wuyong-graph-ir/v1`、`graph_kind=business`、`namespace=business-knowledge`；type/relation 扩展放 node.type、edge.type、properties，不改 core schema。

`reports/business-map-adoption-proposals.jsonl` 只保存 proposal_id、business_map_node_id、proposed_claim、source_refs、reason、confidence、review_required，不写 Business Map。

## Review pack

`review/review-pack.json` 按 Business Map entity/topic 可查询，至少包含 snapshot/manifest digest、topic/entity refs、knowledge level、review_ready、business_rules、invariants、failure_modes、edge_cases、compatibility、acceptance_rules、critical_gaps、conflicts、claim_refs 和 source_refs。每个 L3 Topic 各关键集合必须存在（可以为空仅当对应维度通过 evidence-backed N/A audit）。

Review Pack 是 Agent 执行业务正确性审查的权威消费接口；Agent 不应从 HTML、plan unknown 或自由文本摘要猜测规则。但 Pack 仍是结构化事实、Claim registry 与 `coverage.json` 的确定性 projection，不是第二事实源：critical gaps 只能来自当前 coverage，verification/readiness 不能自行升级，所有条目必须 claim/source closure。Pack 与 coverage/manifest snapshot 不一致时 validation blocked，不得使用旧 Pack Review。

规范性 authority 对中英文一视同仁：verified 的“必须/应当/不得/禁止”等 normative Claim 同样必须闭包到 Tier A，caller 的 `normative=false` 不能绕过。`industry_reference` 即使描述厂商自己的规范措辞也固定为非规范背景，不得进入 L3 normative authority；如需主张领域规则，必须另行抽取正确 claim type 并提供 Tier A。

每个 L2/L3/L4 Topic 保存 evidence-linked `why_it_matters_to_code_review`，说明普通技术 Review 看不出的业务错误。Failure Mode、Edge Case 与 Acceptance 至少保存 id/claim_id、condition、expected_behavior、severity、source_refs、review_impact 和 test_coverage；缺少结构化字段只能作为 basic/candidate，不能让相关维度得 2。Acceptance 输出可执行 checklist，并区分正常、empty、duplicate、disconnect/reconnect、timeout、multi-interface/version mismatch 等适用场景，而不是固定模板冒充 coverage。

## Quality metrics

至少统计 topic_count、review_ready_topic_count、coverage_average、critical_gap_count、critical_conflict_count、source_count、tier_a_source_count、tier_b_source_count、single_source_claim_count、verified_claim_count、candidate_claim_count、stale_claim_count、business_rule_count、invariant_count、failure_mode_count、edge_case_count、acceptance_rule_count。成功目标是 Review Ready Coverage，不是 source_count。

## Freshness and incrementality

Topic 保存 last_researched_at、source_latest_checked_at、knowledge_freshness=`current|aging|stale|unknown|refresh_required`。政策按 source kind/version volatility 区分，不能只用固定 30 天。source version/content digest 改变时，source 及其依赖 Claim/Topic 标 refresh_required，且不得保持 L3/L4；只有下一次对相同 version/digest 的 opened evidence 完成 Claim 复核后才可恢复 current。

更新时比较 Business Map manifest、canonical Topic input/entity digests、existing manifest、source version/content digests、contract version、coverage/next-research gaps 和 conflicts。只追加/刷新 new/changed/stale/refresh-required/unresolved topic；保留未被新 evidence 明确 supersede 的 verified knowledge。局部 `--topic` 不改变未选 Topic 的 ownership/orphan 状态。HTML 可以全量重建，但永远不是 fact source。

Coverage/readiness 状态与 CLI execution outcome 分离。`research_required` 和 `partial` 表示知识生命周期尚在继续但命令成功，exit code 为 0；只有 `blocked|invalid|failed` 等硬错误为 non-zero。任何非错误 exit code 都不能自行把 Topic 升级到 L3/L4，readiness 仍完全由上述 deterministic gates 判定。
