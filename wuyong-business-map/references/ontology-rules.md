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
- 默认 ontology 只作为 bootstrap 草案。
- 不得为追求图谱完整而虚构节点和边。
- unknown node type / edge type 必须 blocked，除非先更新 ontology proposal。
