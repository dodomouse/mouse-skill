# Knowledge Candidate Admission

在创建 Candidate Pack、执行 promotion、处理 supersession/conflict 或接入 Business Knowledge proposal 时读取。

Candidate protocol 当前版本是
`wuyong-business-map/knowledge-candidate-pack/v2`，其 schema owner 是
`templates/knowledge-candidate-pack.schema.json`；
`wuyong-business-map/knowledge-candidate-pack/v1` 只作为 historical compatibility contract，由
`templates/knowledge-candidate-pack-v1.schema.json` 校验。新生成 Candidate（包括 Business Knowledge
bridge）只能使用 v2。Pack 是 admission input，不是事实层；原始 pack 与 decision artifact 分别保存于
`admission/candidates/` 和 `admission/decisions/`。

Runtime 必须按 `schema_version` dispatch validator，不能用 v2 schema 拒绝已经 committed 的 v1 历史
artifact。v1 committed replay 校验 Candidate digest、Transaction/Decision identity、Decision digest 和
transaction schema 后直接返回历史结果，不重新 admission。未 committed v1 只有在当前 target KB identity、
namespace、action record type 和全部字段都可唯一推导时，才生成内存中的 deterministic v2 admission view；
原始 Candidate 文件保持 v1。Decision 与 Transaction 明确记录 `candidate_schema_version`、
`admitted_as_schema_version`、`legacy_migration_applied` 和 migration metadata。任何 target、namespace、
action 或 legacy field 歧义都 fail closed，并报告 `legacy candidate requires explicit migration input`，不得由
模型猜测或静默补齐。

Candidate validation 分为三层，不能互相替代：JSON Schema 只证明 Candidate shape/schema valid；
action、target、evidence 与 transition 棋盘决定 Candidate admissible；完整 prospective snapshot 通过
现有 Source/Claim/Ontology/Identity/Graph/Gap/Conflict/Page/Lifecycle validators，才证明 prospective
Business Map valid。任何一层失败都不得先写 canonical facts 或最终 projection。

Admission 顺序是 source validation → claim provenance → identity → ontology → deduplication →
conflict → evidence qualification。结果仅为 `ADMIT|SUPERSEDE|CONFLICT|REVIEW_REQUIRED|REJECT`。
只有显式、evidence-backed supersession 可以替换旧 claim；冲突不得 last-write-wins。

## Deterministic action transition contract

Schema 顶层 `x-action-matrix` 是 action 支持范围的 machine-readable canonical contract：

| record type | add | update | supersede | conflict | reject | defer |
|---|---:|---:|---:|---:|---:|---:|
| source | allow | allow | allow | block | allow | allow |
| claim | allow | allow | allow | allow | allow | allow |
| entity | allow | allow | block | allow | allow | allow |
| relationship | allow | allow | block | allow | allow | allow |
| verification_gap | allow | allow | allow | allow | allow | allow |
| knowledge_page | allow | allow | block | block | allow | allow |

- `defer` 永远返回 `REVIEW_REQUIRED` 且不改变 canonical fact；`reject` 返回 `REJECT` 且不写 canonical。
- `update` 必须解析到已存在的同类型 target，不能静默变成 add；不存在时返回 `REVIEW_REQUIRED`
  或 `REJECT`。`conflict` 只能保留 conflict/review evidence，不能成为普通 reviewed fact。
- record type 不支持的 action 必须在 Candidate validation 阶段失败，不能忽略。全局
  `proposed_actions` 必须携带 `record_type` 与 target/candidate_id，避免不同记录类型的同名 target
  互相覆盖。
- Duplicate semantic Claim 的 decision 反映 canonical 状态：reviewed/current 才 `ADMIT reuse`；
  conflict 返回 `CONFLICT reuse`；review_required、stale、superseded 返回 `REVIEW_REQUIRED`，其中 stale
  只有经新 evidence 重新验证后才能恢复 current。

## Target binding

Pack 必须携带 `target_binding`。默认 `target_mode: bound`，其 `target_kb_identity` 必须与当前 Business
Map config 的稳定 identity 一致。该 identity 由 namespace/domain 与 canonical manifest identity
构成，不使用绝对路径，因此同一 KB 移动目录后仍可 admission。

只有显式 `target_mode: portable` 才允许跨位置复用，并且必须声明 namespace 或 domain requirement；
当前 KB 不满足约束时 fail closed。Business Knowledge proposal 必须保留 source Business Map identity，
转换后的 Pack 默认绑定该 identity，不能从项目 A 直接 promote 到项目 B。

Business Knowledge proposal 必须先转换成 origin=`business_knowledge` 的 Pack，默认保持
review_required。Code Map 静态证据不能设置 runtime/business verified；user input 必须保持
manual source identity。

## Canonical conflict authority

所有被 admission 保留的 unresolved knowledge conflict 都写入 Business Map canonical Conflict Registry
`index/conflicts.md`；Decision 只描述本次 admission outcome，不能替代长期 conflict storage。Claim value、
entity identity、relationship、verification、alias 与 other conflict 使用同一 record contract，核心字段为
`conflict_id`、`conflict_type`、`subject`、`predicate`、相关 entity/relationship/claim/gap/candidate/source
IDs、`values`、`status`、`review_status`、`created_from_candidate_pack` 与 `created_at`，各类型只需携带适用
字段。产生真实未解决冲突的 `CONFLICT` Decision 必须引用 `conflict_id`；被 `REJECT` 的 Candidate 不进入
registry。`status.conflict_count` 只统计 registry 中未关闭记录；CONTEXT 也只消费符合其轻量 projection
contract 的 canonical conflict，不遍历历史 Decision 猜测冲突。

重要业务/架构决定使用 `claim_type: decision`，可携带 rationale、alternatives、scope、effective_from、
supersedes 和 source refs；如果原始 ADR 已存在，只建立 source/claim/link，原 ADR 继续是环境事实源。
