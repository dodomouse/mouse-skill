# Knowledge Lifecycle Operations

在用户明确 BUILD/MAINTAIN/PROMOTE/PROJECT，或 facade 需要协调这些 operation 时读取；普通查询不加载。

- BUILD：resolve/bootstrap → model-produced Candidate Pack → prospective admission → transactional publish →
  PROJECT → validate。结构创建成功不等于知识完整；结果必须分别报告 `structure_built`、
  `canonical_admitted`、`coverage_state`、`review_required_count`、`conflict_count` 与 `gap_count`。
- MAINTAIN：比较 source digest/state，并调用与 PROMOTE source update/source supersession 相同的 dependency
  invalidation primitive，只传播真实受影响 claim/entity/relation/page/CONTEXT 的 freshness。
- PROMOTE：依次执行 Candidate schema validation、Candidate admissibility、prospective Business Map full
  validation、transactional publish 和 decision finalize。三层 validation 不可混为一层；只有 safe closure
  进入 canonical fact。
- PROJECT：只从 committed canonical snapshot 生成，严格按 Knowledge Page → Coverage → CONTEXT →
  projection manifest/check 排序；输出保存 committed source/canonical digest，check 必须识别
  stale/manual drift。

Admission transaction 是 Business Map 内部的轻量文件事务，不准入 Workflow Runtime，也不建立新的 Agent
Runtime。每个 Candidate Pack 使用 `admission/transactions/<pack-id>/transaction.json`，状态只需
`prepared|publishing|committed|failed`。Transaction 记录 Candidate/Prospective digest、deterministic owned
file set、每个文件 before/after digest 与 publish progress。Prospective snapshot 必须包含所有待发布 canonical
artifact 与 projection metadata，并复用现有 Source/Claim/Ontology/Identity/Graph/Gap/Conflict/Page/Lifecycle
validator；validation PASS 前不得修改 final canonical 或 projection。

Publish crash 后，retry 必须能基于 digest 与 progress 完成 publish、rollback 或安全重算 staging，不能因
Candidate 已存在而永久 blocked。Decision artifact 与 `committed` 状态一致：prepared/publishing 可恢复，
canonical 已全部发布但 Decision 缺失时可验证 owned file digest 后补齐 Decision；任何无法对账的状态 fail
closed。最终 canonical、Decision 与 projection 必须和同输入 clean execution 一致。

PROMOTE 与 BUILD 同时报告 `execution_status` 与 `knowledge_status`。前者表示 admission transaction 或
BUILD coordination/validation 是否成功，后者只允许表达 canonical knowledge 的
`current|partial|conflict|review_required` 等状态。为兼容既有调用方可保留 `status` 作为 execution alias，
但不得让 `status=passed` 暗示所有知识已 reviewed/current。PROMOTE 含 REVIEW_REQUIRED/CONFLICT 时执行
可以成功，knowledge 必须如实降级；BUILD 只有结构成功但 per-entity/scope coverage 缺失时必须是 partial。
MAINTAIN、PROJECT、VALIDATE 与 STATUS 继续使用各自现有 operation status/result contract，不从该双状态
要求推导额外字段。

`scripts/business_map.py` 是轻量 facade，不理解自然语言材料，也不建立 runtime/scheduler。
