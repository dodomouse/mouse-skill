# Graph Build Rules

输入：

- 知识页面
- source registry
- claim map
- ontology
- nodes
- edges
- graph manifest
- index

输出：

- nodes.jsonl
- edges.jsonl
- graph-manifest.json
- graph-build-notes
- 可选 explorer data
- 可选 guided tour

规则：

- Graph 是派生物，不是唯一事实源。
- Source / Claim 是事实链。
- Knowledge page 是解释层。
- Ontology 是类型约束。
- failed / partial source 的边必须降级。
- dangling edge 必须删除或标记 invalid。
- unknown node type / edge type 必须 blocked。
- LLM 可提出 implicit relationship proposal，但不得直接写入 reviewed graph。
