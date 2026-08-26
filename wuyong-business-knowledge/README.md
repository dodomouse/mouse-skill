# wuyong-business-knowledge

从当前项目已有 Business Map 研究外部领域知识，输出可追溯结构化事实、离线 HTML Knowledge Site 和 Code Review Knowledge Pack。它不创建或修改 Business Map。

最简单用法：

```text
cd <project>
$wuyong-business-knowledge
```

若 `<project>/.business-map` 有效，会自动使用；默认输出 `./business-knowledge/`。显式路径：

```text
$wuyong-business-knowledge \
  --business-map-root ./custom-business-map \
  --output-root ./docs/business-knowledge
```

直接脚本入口：

```bash
python3 <skill-root>/scripts/business_knowledge_cli.py.source discover --format json
python3 <skill-root>/scripts/business_knowledge_cli.py.source plan --format json
python3 <skill-root>/scripts/business_knowledge_cli.py.source next-research --format json
python3 <skill-root>/scripts/business_knowledge_cli.py.source research --format json
python3 <skill-root>/scripts/business_knowledge_cli.py.source update --format json
python3 <skill-root>/scripts/business_knowledge_cli.py.source render --format json
python3 <skill-root>/scripts/business_knowledge_cli.py.source validate --format json
python3 <skill-root>/scripts/business_knowledge_cli.py.source run --format json
```

`research` 只摄取 Host 使用真实 Web 得到的 opened-source evidence；`next-research` 输出紧凑的下一轮研究 packet；`update` 是增量全流程，缺少 Host evidence 时返回 `research_required`，不会冒充完成。`update-research` 保留为 `update` 的兼容别名。公开 CLI 适配器保留兼容 `status`，并在每次命令中统一输出 `process_success`、`knowledge_status`、`coverage`、`freshness`、`gaps` 和 `conflicts`；这些字段直接从现有事实模型汇总，不复制事实。`pass|research_required|partial` 的 CLI exit code 均为 0，表示命令正常执行；`blocked|invalid|failed` 及未知硬错误返回 2。只有存在 Topic，每个 Topic 都达到目标等级且覆盖率非 0，所有时效状态均为 `current`，并且不存在任何知识缺口或未解决冲突时，`knowledge_status` 才为 `complete`；无 Topic 时为 `empty`，进程失败且无法安全判断事实层时为 `unavailable`，其余为 `partial`。因此覆盖不足、陈旧、自定义或未知时效状态、知识缺口和冲突都不会因进程退出码为 0 被解释成知识完整。脚本不会把模型记忆或搜索 snippet 当 evidence。研究以 Topic 的 coverage gap 为驱动，每轮记录 query、opened source、Claim 增量和 `next_research`，直到目标 readiness、冲突和 material-review diminishing-return 条件允许停止。

Topic 是稳定的研究/审查单元，可以汇总多个相关 Business Map node；但合并必须有显式 conceptual identity、明确等价关系或合法 supporting 归属关系，相同 label 不是等价证据。无显式 identity 时，不同同名 node 保持不同的稳定 Topic identity；显式 identity 不变时 node rename 保持 Topic ID。它不会复制或改写 Business Map。更新时比较 Business Map/topic input digest、source version/content digest、freshness、gap 和 conflict，只刷新受影响知识。局部 `--topic` 运行不会把其他仍有效 Topic 当成 orphan。

规范性识别覆盖英文及中文“必须/应当/不得/禁止”等表达，并保守排除“对应/响应”等包含单个“应”的普通词。verified normative Claim 仍要求 Tier A；`industry_reference` 始终非规范。Source URL canonicalization 只移除明确 tracking 参数（如 `utm_*`、`fbclid`、`gclid`、`ref_src`），保留可能参与资源身份的 `ref`、version、revision、branch、locale 等语义参数。

权威层次是：

```text
Business Map（只读项目意图）
  → JSON/JSONL Claim 事实与 coverage
  → Review Pack（Agent 的确定性审查入口）
  → HTML Knowledge Articles（人类主阅读界面）
```

HTML 是离线可重建投影，不是事实源。Topic 页面是带 inline evidence、领域模型、规则、失败模式、边界条件、兼容性和验收清单的知识文章；Reading Mode 保留完整背景，Review Mode 聚焦会改变代码审查结论的内容。

L3 表示核心业务审查已就绪；industry/competitor reference 不作为 L3 强制维度。L4 还要求专家级版本/时序、互操作性、primary evidence、独立佐证、冲突和验收深度，不会仅因 coverage 数值满分自动授予。确实不适用的维度可记录 evidence-backed N/A，但不能用 N/A 隐藏未知知识。

验证：

```bash
python3 wuyong-business-knowledge/scripts/business_knowledge_selftest.py
python3 scripts/validate_skills.py
python3 scripts/validate_skill_capabilities_source_adapter.py.source
```

协议索引：

- `references/research-contract.md`：问题树、Source Tier、Claim、冲突、时序和停止条件。
- `references/review-readiness-contract.md`：Coverage、L0–L4、Review Pack、freshness 和增量合同。
- `references/html-data-contract.md`：HTML/搜索/导航与事实投影合同。
