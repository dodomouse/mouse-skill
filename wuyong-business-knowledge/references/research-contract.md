# Research contract

## 目录

1. 输入与优先级
2. Topic consolidation 与 taxonomy
3. 问题树、轮次与 next research
4. Source governance
5. Claim synthesis、冲突与时序
6. 增量与停止条件
7. 命令执行与知识状态
8. 安全与 foundation 边界

## 输入与优先级

从 Business Map ontology 读取实际 node types，不用固定白名单丢弃 extension type。优先关注 Product、Feature、BusinessBehavior、Scenario、Requirement、Protocol、Standard、BusinessObject、DeviceCapability、DataFormat、Process、Workflow、Limitation、RiskBoundary、VerificationGap 等 review-relevant 实体，并保留 unknown type。

优先级为 `critical|high|normal|background`：critical/high 目标 L3，normal 目标 L2，background 目标 L1。核心 feature/behavior、协议、标准、规则、格式、设备能力、关键场景、高风险 failure、compatibility、测试与 Verification Gap 优先；历史、公司介绍和泛背景不得抢占预算。

`data/research-topics.jsonl` 至少保存：`topic_id`、`business_map_node_refs`、`priority`、`target_level`、`known`、`unknown`、`critical_questions`、`question_tree`、`entity_digest`、`last_researched_at`。

## Topic consolidation 与 taxonomy

Topic 是稳定的 research/review subject，不是 Business Map node 的逐节点镜像。规划器先建立 node ↔ Topic linkage；自动 N:1 合并只接受显式稳定 conceptual identity（且标记为 explicit）、`same_topic|knowledge_topic|conceptual_group|same_as` 等明确等价关系，或关系语义允许的 supporting → standalone 归属。`namespace + normalized label` 只能作为 display slug、candidate hint 或 fallback local key，不能成为 cross-node consolidation authority。合并后的 Topic 必须保留全部 `business_map_node_refs`、aliases、输入 node/edge digest 和 consolidation rationale，不能丢失 provenance。

Topic role 至少可表达 `review_subject|cross_cutting_rule|standard_profile|supporting_context`；domain 与 role 是可扩展 taxonomy，不得把 extension role/type 强制归入固定白名单。supporting/background Topic 只有在知识会改变 Review 结论时才升级研究优先级。Topic title、页面或目录不是 identity。显式 conceptual identity 优先作为稳定 canonical identity；否则 identity 至少绑定 Business Map stable node identity 与 namespace，使同一 node 稳定而不同同名 node 不合并。node rename 只有在显式 conceptual identity 不变时保证跨 revision Topic ID 不变，不得通过 label heuristic 猜测 rename。

局部 `--topic` 只限制本轮 plan/research scope。未被选择、但输入 digest 仍存在的 Topic 保持原状态；只有完整 Business Map snapshot 证明所有 linked node 已移除时才标 `business_map_orphaned=true`。合并/拆分产生 identity 迁移时保留 predecessor/successor linkage，不静默复制 verified claims。

## 问题树、轮次与 next research

每个重要 Topic 检查：Definition、Domain Model、Business Rules/Invariants、Standards/Protocols、Inputs/Outputs/Data、Failure Modes、Boundary/Edge Cases、Compatibility/Versions、Testing/Acceptance、Industry/Competitor Reference。

为每个缺口建立独立 definition、standard、engineering、failure、edge-case、testing、compatibility、industry query family。搜索中发现标准号、协议号、版本或 vendor terminology 后，应 narrow/broaden、使用 synonym 并转向该标识的 official 查询。记录 normalized query、topic、round、result source ids，避免重复。

Round 1 broad、Round 2 focused、Round 3+ gap filling 只是模式，不是固定次数，也可以在新 evidence 解锁标准号、版本或关键 failure 后回到 focused。每轮只处理当前 target 与 critical gap 所需的问题，保存 round id、trigger、normalized queries、opened/result source ids、new/changed claim ids、resolved/remaining gaps、material review knowledge delta 和停止判断。

每轮结束生成结构化 `next_research`，而不是自由文本待办：

```yaml
topic_id:
trigger: new_entity|changed_input|coverage_gap|refresh_required|conflict|focused_followup
target_level:
remaining_dimensions: []
critical_questions: []
query_families: []
required_source_tiers: []
known_source_or_standard_ids: []
priority:
stop_if: []
```

没有剩余工作时保存明确的 `next_research: null` 与 stop evidence。新 Topic 只有在其知识会实质改变未来 business-correctness review 时才展开。

## Source governance

- Tier A：标准组织、政府/监管、官方规范/API/技术文档/官方 GitHub、原始论文。
- Tier B：芯片/测试仪器厂商技术文档、大学、专业协会、高质量 application note。
- Tier C：专业技术媒体、技术会议、高质量工程博客或厂商案例。
- Tier D：论坛、Stack Overflow、Reddit、个人博客、社区讨论；只作 edge-case lead 或 anecdotal symptom。

搜索 title/snippet/summary 只用于发现。Claim 只能来自真正打开并读取的 source content。默认只保存 metadata、URL、digest（可得时）、最小相关 excerpt 和 claim linkage，不镜像完整网页或长篇受版权保护文本。不可访问记录 `fetch_status=unavailable`，不得用 snippet 补造。

`data/sources.jsonl` 至少保存 source_id、url、title、publisher、source_type、tier、language、published_at、updated_at、retrieved_at、version、standard_id、topics、status/fetch_status、content_digest、document_family、notes。

相同 canonical URL 去重；canonicalization 只移除明确营销 tracking 参数（`utm_*`、`fbclid`、`gclid`、`mc_cid`、`mc_eid`、`ref_src`）。通用 `ref` 以及 `version|v|revision|rev|branch|lang|language|locale|profile|document|id` 等可能改变资源身份的参数必须保留，因此仅 `ref` 不同的 Source 不得错误去重。同 publisher 或 document family 不算独立 corroboration。current standard/product/API/regulation/version 必须检索当前官方资料并记录 retrieved_at/version。

## Claim synthesis、冲突与时序

`data/claims.jsonl` 至少保存 claim_id、topic_id、statement、claim_type、source_ids、verification_status、confidence、normative、observed_at、valid_from、valid_to、superseded_by、conflicts_with、review_relevance、support_diversity。

claim type 至少支持 definition、domain_model、business_rule、invariant、standard_requirement、input_output、failure_mode、edge_case、compatibility、test_requirement、acceptance_rule、industry_reference、limitation、risk。

含 MUST/SHOULD/SHALL/required/forbidden/prohibited 以及中文“必须/应当/不得/禁止/严禁/不允许/不可/要求”等规范措辞的 normative claim，缺少 Tier A 时只能 candidate。单字“应/不应”只在保守的词句边界成立时识别，不得把“对应/响应/适应”等普通词误判为 normative。Tier D-only claim 不能 normative verified。Industry behavior 固定 `claim_type=industry_reference,normative=false`；包含厂商引用的“必须”等措辞也不自动升级为领域规范，真正的 normative Claim 应另行抽取为 `standard_requirement|business_rule` 并闭包到 Tier A。

`normative` 是由 claim type、statement 与 source semantics 推导的保护属性，不能通过输入 `normative=false` 降级。Tier D 只提供 lead/symptom；除明确标为 anecdotal industry reference 外，Tier D 不单独把任何 review rule、failure expectation、edge behavior 或 acceptance 升为 verified。规范性 Claim 必须闭包到至少一个 Tier A opened source。

重要非标准事实尽量使用两个独立可靠 source；只有一个时写 single-source。冲突写入 `data/conflicts.jsonl`：conflict_id、claim_ids、topic、severity、possible_reason、version_difference、vendor_difference、unresolved。Conflict 至少关联两个已闭包 Claim；缺少 topic 时只能从这些 Claim 的唯一共同 Topic 推导，无法唯一推导即 invalid。

Synthesis 不能产生脱离 Claim 的“总结事实”。每条 definition/domain model prose、rule、invariant、failure、edge case、compatibility、acceptance、图节点/边和知识文章事实段必须携带 `claim_refs`，并满足：

```text
Knowledge item → existing Claim → opened Source
Topic/article   → existing Topic → Business Map node refs
```

独立 typed registry 是 Claim 的便捷投影，不能出现 statements/source refs 与 Claim registry 不一致的第二份事实。Human Note 必须显式标记，不能参与 verified coverage。

不得把 PTP v1/v2、不同产品版本或 vendor 行为压成永恒事实；使用 observed_at、valid_from、valid_to、superseded_by。`superseded_by`、`conflicts_with` 与 conflict claim ids 必须 closure。content/entity digest 只证明输入相同或变化，不证明内容正确。

## 增量与停止条件

manifest 保存 Business Map snapshot digest、每个 Topic 的 canonical input/entity digest、source version/content digest、research contract version 与 owned files。update 比较这些 digest、source freshness、coverage、next_research 和 conflicts，只处理：new/changed Topic、source stale/refresh-required、未达 target、unresolved conflict 或显式 refresh。局部运行不得覆盖无关 verified knowledge；删除/合并只通过明确 orphan/supersession/migration 表达。

source version/digest 首次变化时，将 source、依赖 Claim 和 Topic 标为 `refresh_required` 并撤销其 L3/L4 readiness。只有后续打开相同 version/digest、重新闭包受影响 Claim 后才恢复 current；仅更新时间戳或重复提交旧摘要不能清除。

只有 high-priority topics 达 target、无 critical gap/conflict、critical claims source support 足够，且新一轮不增加 material review knowledge 时停止。Source 数量本身不是指标。

停止按 Topic 记录，project stop 还要求所有 critical/high Topic 无 active `next_research`。N/A 必须经过 applicability audit，不能算作“研究过”。

## 命令执行与知识状态

CLI exit code 只表示 command execution success/failure，JSON `status` 表示 knowledge lifecycle。`pass|research_required|partial` 返回 0；`blocked|invalid|failed` 以及未知硬错误返回 2。`next-research` 或 `update` 返回 `research_required` 表示下一轮 gap 已生成、等待 Host 执行 Web research 后 ingest，是正常 continuation；覆盖尚未达到 target 的 `partial` 也是非错误状态。Business Map 缺失/歧义、invalid data、无效 Web evidence、输出边界等硬阻断继续 non-zero。

## 安全与 foundation 边界

Research Host 必须提供真实 web/search/browser/network capability。模型记忆不能替代 external evidence。只允许 read/search/fetch；不得登录、支付、提交表单、执行 mutation、读取凭据或下载 executable。

Business Map 始终只读；研究只生成 adoption proposal。复用 `wuyong-graph-ir/v1` 和 Wizard 既有安全/并发能力，不新增 Graph DB、embedding/vector store、GraphRAG、SaaS、scheduler 或 Agent runtime。
