# Ontology Rules

默认 ontology 草案：

```yaml
node_types:
  - KnowledgePage
  - Source
  - Claim
  - BusinessObject
  - Product
  - Service
  - Software
  - Device
  - Module
  - API
  - DataModel
  - Process
  - Workflow
  - Role
  - Scenario
  - Feature
  - Spec
  - Requirement
  - Limitation
  - RiskBoundary
  - ExternalEntity
  - Competitor
  - DocumentTemplate
  - GeneratedDocument
  - VerificationGap
  - ReviewTask

edge_types:
  - cites
  - derived_from
  - supports
  - requires
  - compatible_with
  - configured_by
  - used_in
  - compares_with
  - has_feature
  - has_spec
  - has_risk
  - supersedes
  - contradicts
  - same_as
  - part_of
  - generated_from
  - needs_review
  - corroborates
  - implements
  - exposes
  - consumes
  - produces
```

- 目标知识库有 ontology 时，以目标 ontology 为准。
- 明确初始化/维护任务可自动创建默认最小 ontology；它只定义允许的类型，不生成业务事实。
- 不得为追求图谱完整而虚构节点和边。
- unknown node type / edge type 必须先更新 ontology；明确维护任务可在同一任务内更新并重新验证，不要求第二次确认。

共享 Graph IR 的 Business projection 使用通用 `namespace/type/properties` 表达 identity，不要求目标 KB
把 adapter 内部的 `alias` node 强制加入业务 ontology。目标图谱若持久化这些关系，应显式允许：

- `alias_of`：带 evidence 的别名到 canonical business entity；
- `same_as`：带 evidence 的跨标识等价，不等同于物理合并；
- `identity_conflict`：两个 identity/alias 主张冲突，必须保留审查；
- `implements` / `represented_by` 等 cross-domain bridge：必须保留 Business source/claim evidence，
  对端仍由其原 domain authority 管理。

Temporal metadata 统一使用 `observed_at`、`valid_from`、`valid_to`，不为每个时期复制新的 edge type。

## Claim predicate semantics

Claim 的值冲突由目标 ontology 的 `claim_predicates` 显式声明决定，例如：

```yaml
claim_predicates:
  current_firmware:
    cardinality: single
    value_semantics: exclusive
  supports_interface:
    cardinality: multi
    value_semantics: set
```

- `cardinality` 的 canonical enum 只有 `single|multi`。未声明 predicate 使用 unknown/multi-safe
  语义，不得仅因同一 subject/predicate 的 object 不同而自动判为矛盾。
- 只有 `single` predicate、canonical subject 相同、有效时间区间重叠且 object 不同，才能自动
  形成 claim/value conflict。时间区间按半开区间 `[valid_from, valid_to)` 比较；边界相接不重叠，
  缺少一端表示开放区间。
- `value_semantics` 可选 `exclusive|set|range|ordered|unknown`，用于解释值集合，不得绕过
  `cardinality` 或自动选择 conflict winner。
- `claim_predicates` 是 ontology 的一部分；Candidate Pack 只能通过受校验的 `ontology_updates`
  提议变化，不能把具体 predicate 名称硬编码到 Python 冲突规则中。
