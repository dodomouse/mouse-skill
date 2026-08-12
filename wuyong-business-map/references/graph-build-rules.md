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

## Unified Graph IR business projection

- Business Graph 写入共享 Graph IR 时使用 `business` namespace；共享 IR 是交换格式，不取代
  source registry、claim map 或目标 ontology。
- Business entity 的 canonical identity 与 alias 分开投影。Alias 使用独立 node 与
  `alias_of` edge，必须携带可解析的 source/claim evidence；不得仅因文本相同自动合并实体。
- 存在显式 `canonical_key` 时，canonical entity identity 恰好是 `namespace + type + canonical_key`，
  Graph IR entity ID 也只由这三个值派生；legacy ID、
  label、locator 与 revision 都是可变 observation，legacy rename 不得改变 entity/alias/relation ID。
  未迁移的旧记录可暂以 legacy ID 作为兼容 key，但在补齐 canonical key 前不能宣称 rename-stable。
- 同一 namespace、type 与 `canonical_key` 被多个 legacy entity 主张时必须 fail closed 并报告
  identity collision；不得以输入顺序、recency 或 last-write-wins 覆盖其中一方。
- `same_as` 只表达有证据支持的等价关系。多个实体共享 alias、存在显式 identity conflict，或
  证据不足时必须保持多个候选并返回 ambiguity，不能按 recency 选一个。
- Identity conflict 使用显式 `identity_conflict` edge；它是需要审查的事实，不是删除其中一方的指令。
- Node、alias 与 relation 的时间范围统一使用 `observed_at`、`valid_from`、`valid_to`；历史事实不得
  因当前查询时点不活跃而从 canonical graph 丢失。
- Candidate entity namespace 的唯一派生顺序是：显式 candidate namespace、目标 KB config 的
  namespace/domain、当前 Business Map 唯一 default namespace。仍不能唯一确定时返回
  `REVIEW_REQUIRED`；禁止从 label 猜 namespace。
- Legacy entity 已有 namespace identity 时必须继续复用；无 namespace 的旧记录仅在项目 namespace
  唯一确定时映射到该 namespace，并保留原 entity ID。不得因迁移补字段而重编号，也不得把两个
  namespace 中同 type/key 的实体合并。
- Business ↔ Code/System 的 cross-domain bridge 必须引用 Business source/claim evidence，并验证
  对端 node 存在；静态代码 bridge 仍是 `static_code_evidence`，不能提升为 runtime/business verified。
