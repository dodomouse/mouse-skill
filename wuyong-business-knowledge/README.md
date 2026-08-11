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
python3 <skill-root>/scripts/business_knowledge.py discover --format json
python3 <skill-root>/scripts/business_knowledge.py plan --format json
python3 <skill-root>/scripts/business_knowledge.py research --format json
python3 <skill-root>/scripts/business_knowledge.py render --format json
python3 <skill-root>/scripts/business_knowledge.py validate --format json
python3 <skill-root>/scripts/business_knowledge.py run --format json
```

`research`/`update-research` 需要 Host 的真实 Web 能力；脚本不会把模型记忆或搜索 snippet 当 evidence。JSON/JSONL/Graph IR 是事实源，HTML 是离线可重建投影。

验证：

```bash
python3 wuyong-business-knowledge/scripts/business_knowledge_selftest.py
python3 scripts/validate_skills.py
python3 scripts/validate_skill_capabilities.py
```

协议索引：

- `references/research-contract.md`：问题树、Source Tier、Claim、冲突、时序和停止条件。
- `references/review-readiness-contract.md`：Coverage、L0–L4、Review Pack、freshness 和增量合同。
- `references/html-data-contract.md`：HTML/搜索/导航与事实投影合同。
