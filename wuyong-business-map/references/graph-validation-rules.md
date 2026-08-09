# Graph Validation Rules

检查项：

1. nodes 是否 JSONL 可解析
2. edges 是否 JSONL 可解析
3. 每条 edge 的 source / target 是否存在
4. node.type 是否在 ontology
5. edge.type 是否在 ontology
6. Claim 节点是否能追溯到 claim map
7. Source 节点是否能追溯到 source registry
8. failed source 是否被 claim 引用
9. partial source claim 是否 review_required
10. static_code_evidence 是否被写成 runtime_verified
11. public_output_allowed 是否引用 internal_only source
12. 是否存在重复 source URL
13. 是否存在重复 claim_id
14. 是否存在 graph orphan
15. graph manifest 是否覆盖当前图谱文件
16. canonical business identity 是否稳定且 legacy identity 可回溯
17. alias / same_as / identity_conflict 是否有可解析 evidence
18. temporal interval 是否有效，查询时点是否只影响 resolution 而不删除历史事实
19. cross-domain bridge 对端是否存在，且是否保留 source/claim evidence level

结果规则：

- 任一 parse error 或 dangling edge 为 failed。
- unknown type 为 blocked，除非存在 ontology update proposal。
- orphan 可以是 warning，但必须在质量审计中列出。
- alias 文本相同但指向多个非等价实体时必须报告 ambiguity；不得自动 latest-wins。
- `same_as` 与 `identity_conflict` 同时存在时必须保留 conflict diagnostic，不得静默 collapse。
- `valid_to < valid_from` 为 failed。
- 缺 evidence 或 dangling endpoint 的 cross-domain bridge 为 failed。
