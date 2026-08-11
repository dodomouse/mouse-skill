# Research contract

## 目录

1. 输入与优先级
2. 问题树与轮次
3. Source governance
4. Claim、冲突与时序
5. 停止条件与安全

## 输入与优先级

从 Business Map ontology 读取实际 node types，不用固定白名单丢弃 extension type。优先关注 Product、Feature、BusinessBehavior、Scenario、Requirement、Protocol、Standard、BusinessObject、DeviceCapability、DataFormat、Process、Workflow、Limitation、RiskBoundary、VerificationGap 等 review-relevant 实体，并保留 unknown type。

优先级为 `critical|high|normal|background`：critical/high 目标 L3，normal 目标 L2，background 目标 L1。核心 feature/behavior、协议、标准、规则、格式、设备能力、关键场景、高风险 failure、compatibility、测试与 Verification Gap 优先；历史、公司介绍和泛背景不得抢占预算。

`data/research-topics.jsonl` 至少保存：`topic_id`、`business_map_node_refs`、`priority`、`target_level`、`known`、`unknown`、`critical_questions`、`question_tree`、`entity_digest`、`last_researched_at`。

## 问题树与轮次

每个重要 Topic 检查：Definition、Domain Model、Business Rules/Invariants、Standards/Protocols、Inputs/Outputs/Data、Failure Modes、Boundary/Edge Cases、Compatibility/Versions、Testing/Acceptance、Industry/Competitor Reference。

为每个缺口建立独立 definition、standard、engineering、failure、edge-case、testing、compatibility、industry query family。搜索中发现标准号、协议号、版本或 vendor terminology 后，应 narrow/broaden、使用 synonym 并转向该标识的 official 查询。记录 normalized query、topic、round、result source ids，避免重复。

Round 1 broad、Round 2 focused、Round 3+ gap filling 只是模式，不是固定次数。新 Topic 只有在其知识会实质改变未来 business-correctness review 时才展开。

## Source governance

- Tier A：标准组织、政府/监管、官方规范/API/技术文档/官方 GitHub、原始论文。
- Tier B：芯片/测试仪器厂商技术文档、大学、专业协会、高质量 application note。
- Tier C：专业技术媒体、技术会议、高质量工程博客或厂商案例。
- Tier D：论坛、Stack Overflow、Reddit、个人博客、社区讨论；只作 edge-case lead 或 anecdotal symptom。

搜索 title/snippet/summary 只用于发现。Claim 只能来自真正打开并读取的 source content。默认只保存 metadata、URL、digest（可得时）、最小相关 excerpt 和 claim linkage，不镜像完整网页或长篇受版权保护文本。不可访问记录 `fetch_status=unavailable`，不得用 snippet 补造。

`data/sources.jsonl` 至少保存 source_id、url、title、publisher、source_type、tier、language、published_at、updated_at、retrieved_at、version、standard_id、topics、status/fetch_status、content_digest、document_family、notes。

相同 canonical URL 去重；同 publisher 或 document family 不算独立 corroboration。current standard/product/API/regulation/version 必须检索当前官方资料并记录 retrieved_at/version。

## Claim、冲突与时序

`data/claims.jsonl` 至少保存 claim_id、topic_id、statement、claim_type、source_ids、verification_status、confidence、normative、observed_at、valid_from、valid_to、superseded_by、conflicts_with、review_relevance、support_diversity。

claim type 至少支持 definition、domain_model、business_rule、invariant、standard_requirement、input_output、failure_mode、edge_case、compatibility、test_requirement、acceptance_rule、industry_reference、limitation、risk。

含 MUST/SHOULD/required/forbidden/protocol invariant/legal/standard requirement 的 normative claim，缺少 Tier A 时只能 candidate。Tier D-only claim 不能 normative verified。Industry behavior 固定 `claim_type=industry_reference,normative=false`。

重要非标准事实尽量使用两个独立可靠 source；只有一个时写 single-source。冲突写入 `data/conflicts.jsonl`：conflict_id、claim_ids、topic、severity、possible_reason、version_difference、vendor_difference、unresolved。不得把 PTP v1/v2、不同产品版本或 vendor 行为压成永恒事实；使用 observed_at、valid_from、valid_to、superseded_by。

## 停止条件与安全

只有 high-priority topics 达 target、无 critical gap/conflict、critical claims source support 足够，且新一轮不增加 material review knowledge 时停止。Source 数量本身不是指标。

Research Host 必须提供真实 web/search/browser/network capability。模型记忆不能替代 external evidence。只允许 read/search/fetch；不得登录、支付、提交表单、执行 mutation、读取凭据或下载 executable。
