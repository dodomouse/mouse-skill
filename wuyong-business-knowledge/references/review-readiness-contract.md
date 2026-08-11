# Review readiness and data contract

## Coverage matrix

字段固定为 `definition`、`domain_model`、`business_rules`、`standards`、`inputs_outputs`、`failure_modes`、`edge_cases`、`compatibility`、`testing`、`industry_reference`，值为 0、1、2。

- L0：只有名称，无可靠解释。
- L1：definition、terminology、basic purpose，可帮助理解命名。
- L2：definition/domain model/basic flow/important I/O/main standard/major concepts，可帮助理解实现。
- L3：Definition、Domain Model、Business Rules、Invariants、Standards、I/O、Failure Modes、Edge Cases、Compatibility、Testing/Acceptance 均有 review-usable knowledge；总体至少 80%，且 business_rules、failure_modes、edge_cases、testing 均为 2，无 critical gap 和 unresolved critical conflict。
- L4：关键标准、协议或高风险复杂 Domain 的历史版本、差异、互操作性、法规和深入行业实现；默认不要求全部 Topic 达到。

若关键维度缺失，记录 unresolved critical knowledge gap 且 `review_ready=false`，不得用高总分绕过。`data/coverage.json` 保存 topic 逐维分数、target/current level、overall percent、critical gaps/conflicts 和 metrics。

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

Source id、claim source_ids、knowledge claim/source refs、relationship endpoints、Business Map node refs 必须 closure。verified claim 不得引用缺失 source。Graph 使用 `wuyong-graph-ir/v1`、`graph_kind=business`、`namespace=business-knowledge`；type/relation 扩展放 node.type、edge.type、properties，不改 core schema。

`reports/business-map-adoption-proposals.jsonl` 只保存 proposal_id、business_map_node_id、proposed_claim、source_refs、reason、confidence、review_required，不写 Business Map。

## Review pack

`review/review-pack.json` 按 Business Map entity/topic 可查询，至少包含 business_rules、invariants、failure_modes、edge_cases、compatibility、acceptance_rules、critical_gaps、source_refs。每个 L3 Topic 各关键集合必须存在（可以为空仅当 evidence 明确证明不适用）。

每个 L2/L3 Topic 保存 `why_it_matters_to_code_review`，说明普通技术 Review 看不出的业务错误。Failure Mode 保存 id、condition、expected_behavior、severity、source_refs、review_impact；Edge Case 保存 expected behavior、severity、evidence、test coverage；Acceptance 输出可执行 checklist。

## Quality metrics

至少统计 topic_count、review_ready_topic_count、coverage_average、critical_gap_count、critical_conflict_count、source_count、tier_a_source_count、tier_b_source_count、single_source_claim_count、verified_claim_count、candidate_claim_count、stale_claim_count、business_rule_count、invariant_count、failure_mode_count、edge_case_count、acceptance_rule_count。成功目标是 Review Ready Coverage，不是 source_count。

## Freshness and incrementality

Topic 保存 last_researched_at、source_latest_checked_at、knowledge_freshness=`current|aging|stale|unknown|refresh_required`。政策按 source kind/version volatility 区分，不能只用固定 30 天。source version/digest 改变时标 refresh_required。

更新时比较 Business Map manifest/node digests、existing manifest、source freshness、coverage gaps/conflicts。只追加/刷新 new/changed/stale/unresolved topic；保留未被新 evidence 明确 supersede 的 verified knowledge。HTML 可以全量重建，但永远不是 fact source。
