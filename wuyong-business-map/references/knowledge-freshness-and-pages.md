# Knowledge Freshness, Coverage and Pages

在 source digest/state 改变、生成/校验 Knowledge Page、计算 coverage 或刷新 projection 时读取。

Source 状态：unchanged/changed/stale/unavailable/superseded。改变只传播到依赖 claim、entity、
relationship、page 和 CONTEXT；canonical record 不被静默删除。Claim 使用
current/review_required/conflict/superseded/stale。

MAINTAIN、PROMOTE source update、source supersession 与后续 ingestion refresh 必须调用同一个
deterministic dependency invalidation primitive。Source content digest/version 改变或进入 stale、
unavailable、superseded 后，所有依赖旧内容的 claim 先进入 stale/review_required，再传播到 entity、
relationship、Knowledge Page 和 CONTEXT。Candidate Pack 同时携带更新 Source 与重新 reviewed Claim
时，也必须先完成 invalidation；只有该 Pack 中重新形成 evidence closure 的 Claim 及其直接依赖可以恢复
current，其他旧依赖不能随 Source 自动恢复。Page/CONTEXT 仍需重新 PROJECT。

Coverage 的基本单元是 canonical Entity/Business Scope Object。每个 entity 按 identity、definition、
purpose、relationships、business_rules、workflow、inputs_outputs、constraints、verification、
source_coverage 输出 missing/candidate/reviewed/conflict/verification_gap/not_applicable 之一；状态必须从该
entity 的 claim closure、incident relationships、相关 gap/conflict 与 source closure 推导，不能用全库任意
Claim 填充某个 entity。输出同时包含 aggregate 的 entity_count、reviewed_dimension_count、
missing_dimension_count、conflict_dimension_count、verification_gap_count；percentage 只能是辅助，不能成为
评分或 admission gate。

Target config 的 `business_scope` 用于报告 scope gap：声明的 devices/products/processes 等对象类别完全没有
canonical entity 覆盖时必须显式列出。`not_applicable` 只能来自明确 scope/ontology 语义，不能把未知或缺失
自动改写为不适用。Business Map Coverage 回答项目知识结构缺什么；Business Knowledge Coverage 继续独立
回答外部领域研究是否 Review Ready，两者不得合并。

Knowledge Page 内容由强模型合成；manifest 保存 page/subject/claim/relation/gap/source refs、content
digest 与 generated-from digest。缺任一 canonical ref、引用非 reviewed claim 或源变化时页面不得
保持 current。页面和 CONTEXT 都是 generated projection，不是 Source of Truth，也不能在 admission
transaction 未 committed 时写入最终路径。PROJECT 的确定性顺序是 committed canonical snapshot →
Knowledge Page → Coverage → CONTEXT → projection manifest/check；所有 projection 必须绑定同一个
committed canonical digest。

Unresolved conflict 的唯一可查询事实源是 canonical `index/conflicts.md`，而不是 admission Decision 历史。
Coverage/status 从该 registry 推导 conflict 计数；PROJECT 的 Important Ambiguities 只投影仍 open、引用闭合、
主体进入轻量 Context selection 且具有受支持 ambiguity closure 的记录。Entity identity/alias 仅在 selection
与 evidence closure 均满足时投影；Relationship、Verification 等不符合轻量 projection contract 的 conflict 仍长期保留在 registry，不得为追求 Context 展示而
丢弃或改写。
