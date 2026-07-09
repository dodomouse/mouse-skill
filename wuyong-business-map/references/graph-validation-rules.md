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

结果规则：

- 任一 parse error 或 dangling edge 为 failed。
- unknown type 为 blocked，除非存在 ontology update proposal。
- orphan 可以是 warning，但必须在质量审计中列出。
