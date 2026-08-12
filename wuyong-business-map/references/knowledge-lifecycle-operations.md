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

状态语义严格为 `prepared → publishing → committed`，其中 `failed` 是 fail-closed/explicit recovery policy；
`prepared` 可安全重算或开始 publish，`publishing` 只能 finish-forward/reconcile，`committed` 是不可逆回退的
terminal state。Publish/resume API 只接受 prepared/publishing；committed replay 必须走独立 historical-result
read path，永远不读历史 canonical before/after digest 决定写入、不改回 publishing、不重新发布 canonical
file、Knowledge Page 或 Decision，也不得用旧 Transaction 覆盖后来合法状态。相同 Pack replay 返回自己的
历史 Decision，设置 `idempotent_replay=true` 和 `changed_canonical_artifacts=[]`。

Publish crash 后，retry 必须能基于 digest 与 progress finish-forward 或安全重算 staging，不能因 Candidate
已存在而永久 blocked。Committed replay 仍须校验原始 Candidate digest、Transaction/Decision identity、
Decision digest 与 transaction schema，但不要求当前 KB digest 等于当年 before/after 状态。Decision 缺失时，
只有 Transaction 保存的 committed Decision（或仍存在且 digest 相符的 staged Decision）足以确定性修复；
修复只写 Decision，绝不重发 canonical files。Decision 被修改、Candidate 缺失或 provenance 无法对账时
fail closed。Candidate、Decision 与 Transaction metadata 长期保留；staging 只是 recovery artifact，committed
后可保留或清理，历史 replay 不依赖其永久存在。

会修改同一 canonical Business Map 的 PROMOTE publish/recovery、MAINTAIN 与 PROJECT lifecycle write 由
`admission/.writer-lock` 串行化。Lock 通过 exclusive create 建立，记录 pid、host、started_at、operation 和
candidate_pack_id；仅同 host 且进程确定不存在时自动清理 stale lock，其他 active、foreign-host、malformed
或无法证明 stale 的 lock 一律 fail closed。该锁不引入 Workflow Runtime、数据库、服务进程或用户确认。

PROMOTE 与 BUILD 同时报告 `execution_status` 与 `knowledge_status`。前者表示 admission transaction 或
BUILD coordination/validation 是否成功，后者只允许表达 canonical knowledge 的
`current|partial|conflict|review_required` 等状态。为兼容既有调用方可保留 `status` 作为 execution alias，
但不得让 `status=passed` 暗示所有知识已 reviewed/current。PROMOTE 含 REVIEW_REQUIRED/CONFLICT 时执行
可以成功，knowledge 必须如实降级；BUILD 只有结构成功但 per-entity/scope coverage 缺失时必须是 partial。
MAINTAIN、PROJECT、VALIDATE 与 STATUS 继续使用各自现有 operation status/result contract，不从该双状态
要求推导额外字段。

`scripts/business_map.py` 是轻量 facade，不理解自然语言材料，也不建立 runtime/scheduler。
