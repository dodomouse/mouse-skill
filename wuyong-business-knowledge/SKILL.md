---
name: wuyong-business-knowledge
description: 当用户要从已有 Business Map 联网研究外部标准与行业资料，生成业务复核材料与离线 HTML 知识站点时使用。
---

# Wuyong Business Knowledge

把 Business Map 的 Project Business Truth 扩展为 External Domain Knowledge，供后续将 Intent、Domain Knowledge 与 Code Map 的 Implementation Truth 对照，判断 Business Correctness。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - claude-opus
  - gemini
  - stronger-successor-models
weak_model_compatibility: best-effort
business_map_required: true
business_map_access: read_only
default_output_root: <cwd>/business-knowledge
fact_layer: JSON/JSONL/Graph IR
primary_human_view: static offline HTML
may_access_credentials: false
```

## 优先入口

从用户当前项目目录运行：

```bash
python3 <skill-root>/scripts/business_knowledge_cli.py.source run --format json
```

显式路径：

```bash
python3 <skill-root>/scripts/business_knowledge_cli.py.source run \
  --business-map-root ./custom-business-map \
  --output-root ./docs/business-knowledge \
  --format json
```

公开调用 `$wuyong-business-knowledge` 归一化到 Wizard 的 `business-knowledge` route modifier；它不建立第二套任务生命周期。普通 README、单文件 Bug、格式化和普通重构不得自动触发。

## 不可弱化的依赖与边界

1. 在 `discover|status|plan|research|update|update-research|render|validate|run` 前先解析并验证 Business Map。
2. `--business-map-root` 最高优先；显式路径无效立即返回 `blocked/business_map_required`，不得搜索替代目录。
3. 未显式指定时以执行瞬间的 `Path.cwd()` 为搜索根；有效 `<cwd>/.business-map` 优先，否则只在 cwd 内搜索。不得跟随 symlink、junction 或 reparse point；必须裁剪 generated/volatile roots。
4. 找不到时返回 `blocked/business_map_required`；多个同等候选返回 `blocked/business_map_ambiguous` 和 candidates。不得自动创建或 bootstrap Business Map，也不得开始联网研究。
5. Business Map 始终只读。研究结论只生成 `reports/business-map-adoption-proposals.jsonl`，不得修改其 source、claim、node、edge 或 verified fact。需要回流时由 Business Map authority 执行 `business_map.py promote --business-knowledge-root ...`，先转换为 origin=`business_knowledge` 的 Candidate Pack，再 admission；proposal 默认保持 review_required。
6. 默认输出严格为 `<cwd>/business-knowledge/`。仓库外路径只接受用户明确的 `--output-root`；拒绝 symlink/reparse 越界和 `no_touch`。已有输出只替换 manifest 声明归属的文件，未知用户文件不得覆盖。
7. 禁止新增 Graph DB、embedding/vector database、GraphRAG、SaaS、Scheduler、复杂 Agent Runtime，禁止复制 Business Map、Code Map 或第二套 Graph 基础设施。Graph 只投影为既有 `wuyong-graph-ir/v1`，不得修改 Graph IR core。

缺失 Business Map 时必须直接报告：

```text
Business Map is required before Business Knowledge can be researched.
No valid Business Map was found under <cwd>.
Create/build the Business Map first or specify --business-map-root.
```

## 命令合同

- `discover`：只解析 Business Map 与 output root，输出 JSON，不写 Knowledge。
- `status`：读取 Business Map 与既有 manifest，报告 coverage、freshness、gaps 和变更候选。
- `plan`：读取 Business Map，生成 `data/research-topics.jsonl`；不联网。
- `research`：要求 Host 提供真实 web/search/browser/network research capability；执行 gap-driven research、claim/coverage 更新。
- `update` / `update-research`：比较 Business Map entity digest、source freshness、coverage gaps 和 conflicts，仅刷新 new/changed/stale/unresolved 项；不无理由覆盖 verified knowledge。
- `render`：只从结构化 data 重建 HTML、search index、Review Pack 与 Graph IR；不得联网或从 HTML 反向恢复事实。
- `validate`：验证 Business Map dependency、source/claim closure、normative tier、conflict/temporal、coverage/readiness、Graph、Review Pack、HTML links、search index 和 manifest。
- `run`：`discover → plan → research/update → render → validate`；任何前置阻断立即停止且不创建 output。

公共参数至少支持 `--business-map-root`、`--output-root`、`--format json`、`--topic`、`--refresh`。研究由当前强模型原生使用 Host Web 工具执行；脚本只固化输入输出、验证和 readiness 合同，不伪造浏览能力。

公开 CLI 由 `business_knowledge_cli.py.source` 统一输出兼容 `status`、`process_success`、`knowledge_status`、`coverage`、`freshness`、`gaps` 和 `conflicts`，全部来自同一事实模型。exit code 只表示命令是否正常：`pass|research_required|partial` 返回 0，其他硬错误返回 2；普通知识缺口仅使 `knowledge_status=partial`。

## Research 与 evidence 合同

执行 `plan|research|update` 时按需完整读取 [research-contract.md](references/research-contract.md)。硬规则：

- 先从 Business Map entity 推导 Knowledge Gap，再展开 `Entity → Dimension → Question → Query Family`；不得使用一个万能 query。
- research/update 缺少真实 Web 能力时返回 `blocked/web_research_unavailable`。模型记忆与搜索结果 snippet 不能成为 verified external evidence。
- Source 分 Tier A/B/C/D；英文及中文“必须/应当/不得/禁止”等规范性 Claim 原则上必须有 Tier A，且不能因 caller 传入 `normative=false` 而降级；“对应/响应”等词中的单个“应”不得误判。Tier D 只能发现线索或症状。行业/竞品行为必须为非规范 `industry_reference`，即使陈述引用厂商的规范措辞也不能冒充领域规范。
- 保持 `Source → Claim → Knowledge Entity → HTML`。verified claim 必须闭包到已打开的真实 source；重要非标准事实尽量由两个独立可靠 publisher 佐证，单源必须显式标记。
- 冲突不得静默择一；保存版本、vendor、observed/valid/superseded 时序。critical unresolved conflict 阻止 L3。
- 研究以 coverage/readiness/critical gaps/conflicts 和 diminishing return 停止，不按字数、网页数、source 数或固定轮数停止。
- Web 只允许 search/read/fetch；不登录、不支付、不提交表单、不执行生产 mutation、不下载可执行文件。

Topic 是稳定的“研究与 Review 决策单元”，不是 Business Map node 的机械副本。N:1 合并必须有显式稳定 conceptual identity、`same_topic|knowledge_topic|conceptual_group|same_as` 等明确等价关系，或语义明确的 supporting → standalone 归属关系；相同 label 及其 fallback local key 只能作为显示/candidate hint，不能证明等价。无显式 identity 时 Topic identity 绑定 Business Map stable node identity 与 namespace，因此同一 node 稳定、不同同名 node 不合并；node rename 只有在显式 conceptual identity 不变时保证 Topic ID 不变。合并后完整保留 `business_map_node_refs`。Topic taxonomy 可包含 review subject、cross-cutting rule、standard/profile 与 supporting context，必须保留 extension role/type，不能把 unknown type 丢弃。按 `--topic` 局部规划时，未选但仍存在于 Business Map 的 Topic 不得被标为 orphan。

研究轮次由 gap 驱动。每轮保存实际 query/source/claim 增量，并生成结构化 `next_research`：剩余 gap、下一问题、query family、所需 source tier、触发原因和停止判断。`broad → focused → gap-filling` 是可重复模式，不是固定三轮。Synthesis 只能从已闭包 Claim 形成：每条事实性文章陈述、rule、invariant、failure、edge case、compatibility 和 acceptance 都必须可追到 claim id，再追到 opened source；计划文本、模型摘要或 HTML prose 不得越过 Claim 层成为知识。

## Review readiness 与事实层

执行 `plan|validate|render` 时按需完整读取 [review-readiness-contract.md](references/review-readiness-contract.md)。

- 每个重要 Topic 使用 10 维 Coverage Matrix，每维 `0 missing | 1 basic | 2 review-usable evidence-backed`。
- Knowledge Level 为 L0 Unknown、L1 Glossary、L2 Engineering Context、L3 Review Ready、L4 Domain Expert Reference。
- L3 要求总体 coverage 至少 80%，且 business rules、failure modes、edge cases、testing/acceptance 均为 2，无 critical gap 与 unresolved critical conflict；否则 `review_ready=false`。
- JSON/JSONL/Graph IR 是唯一事实层，HTML 是可删除、可全量重建的派生投影。人工补充只进入 `data/manual-notes.jsonl` 并标为 Human Note。
- 每个 L2/L3/L4 Topic 必须回答 “Why It Matters to Code Review”，指出技术上成立但业务上错误的实现。
- `review/review-pack.json` 按 Business Map entity 输出 rules、invariants、failure modes、edge cases、compatibility、acceptance、critical gaps 和 source refs。

Coverage 的适用性与分数分离。维度只有经证据支持并记录 rationale/claim refs 才能标 `not_applicable`；N/A 不计分母，但不得用来掩盖 unknown。critical 维度的 N/A 必须说明为什么对应业务规则、失败、边界或验收在该 Topic 中确实不存在，以及未来什么变化会使它重新适用。`industry_reference` 对 L3 是可选背景，不得因缺少竞品资料否决已经满足核心 Review 合同的 Topic。

L4 不是“十维全为 2”的自动别名。它还要求专家级版本/时序覆盖、互操作或差异分析、规范事实的 primary evidence、关键非规范事实的独立佐证、冲突收敛和足以审查实现与测试的 acceptance 深度；未满足时最高保持 L3。Review Pack 是 Agent 的权威消费入口，但仍是事实层和 `coverage.json` 的确定性派生物：其 readiness、critical gaps 和 claim/source refs 必须与同一 snapshot 完全一致，不能自行补事实或升级状态。

静态站点合同按需读取 [html-data-contract.md](references/html-data-contract.md)。站点必须离线可读并支持搜索、键盘、打印和窄屏；从同一事实模型生成两个独立入口及独立索引：默认 Reader View 不展示 claim/source 内部 ID、证据映射和审核字段；Reviewer/Agent View 保留这些字段及缺口、冲突、时效和来源质量。

## 并行研究

沿用 Wizard 的 `opportunistic-safe-fanout`：不同 Topic/Question 且无共享写状态时可用临时 subagents 并行研究；不固定角色或 agent 数，不新增 scheduler。按 canonical URL、publisher/document family 和 normalized query 去重，由主任务合并 Claim；worker 结果不替代 Verification Gate。

## 原子发布与增量更新

研究和 render 先写完整 staging，完成结构验证后按整批 snapshot 原子发布。manifest 记录 schema、Business Map digest、topic input/entity digests、source version/content digests、owned generated files、research time 和 source freshness。第二次运行只研究 new/changed topic input、stale/refresh-required knowledge、未达 target 的 gap、unresolved conflict 与明确请求的 refresh；保留未被新 evidence 明确 supersede 的 verified knowledge。source version/digest 首次变化必须阻止依赖 Topic 的 L3/L4；后续对相同 version/digest 的 opened evidence 完成复核后才可清除 `refresh_required`。HTML 允许全量重建。失败不得留下新旧混合 data、Graph、Review Pack、search 或 manifest。

## 交付与验证

分支规则只有在对应条件成立时，才按 `../registry/context-pointers.json` 中本 Skill 的
`load_when` 选择单个 reference；不得启动时 read-all。

最低验证：

```bash
python3 wuyong-business-knowledge/scripts/business_knowledge_selftest.py
python3 wuyong-business-knowledge/scripts/business_knowledge_cli.py.source validate --format json
python3 scripts/validate_skills.py
python3 scripts/validate_skill_capabilities_source_adapter.py.source
```

通过必须来自命令 exit code 与结构化 validator；计划、未执行 checklist、搜索 snippet、HTML 文本、子 Agent 声明或模型记忆都不是 PASS evidence。未运行写 `unverified`；Web 不可用、Business Map 缺失/歧义或 provenance/readiness 硬门失败写 `blocked`；合法但覆盖未达目标写 `partial`，不得假装 L3。
