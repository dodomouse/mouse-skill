---
name: wuyong-codereview
description: 当任务需要对 diff、PR、branch 或提交做资深开发级全局代码审查，并结合 code-map、知识库、调用链、状态链、数据链和资源链判断真实风险时使用。
---

# wuyong-codereview

`wuyong-codereview` 是内部资深开发级代码审查能力。它不是关键词匹配器，也不是单文件 diff 评论器；它要求先理解改动在系统中的业务角色和全局影响，再输出可复核、可验证、可拒绝的风险项。

## 优先入口

- 详细规则：`references/senior-global-code-review.md`
- 安全 helper：`scripts/codex_review.py`，用于选择 local / branch / commit review target，并以安全默认方式调用 `codex review`。
- Code Map Review Context：`scripts/code_map_review_context.py`，当存在 code-map JSON / SQLite 或用户提供 changed-node / behavior 时，生成 `codeMapReviewContext`。
- 结构化代码地图查询内核：`../wuyong-code-map/scripts/code_map.py`，由 code-map context helper 调用，不扫描真实项目。
- 默认知识库候选：用户指定的 `KNOWLEDGE_ROOT`；若未指定且 `D:\workspace\company-knowledge` 存在，可作为只读全局知识库候选。
- 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`
- 调用方：由 `wuyong-task-wizard`、closeout / publish route、`wuyong-change-impact-reviewer` 或 review 流程按需调用；不新增公开主菜单项。
- V8.0 runtime foundation：当 review target 是 branch、commit、tag、PR 或 commit range，且需要隔离读取时，可按需使用 `wuyong-runtime-foundation.worktree-adapter` 的 read-only branch/commit review；candidate patch worktree 只在明确授权时使用。

## 核心约束

- 这是 advisory review，不自动改代码、不 commit、不 push、不创建 PR。
- `scripts/codex_review.py` 只负责目标选择、命令构造、dry-run、可选并行测试和 review 输出归档；不得把 review 发现自动应用到工作区。
- `--yolo` 或 `AISKILL_CODEX_REVIEW_YOLO=1` 只允许在用户明确授权危险 sandbox bypass 后使用；默认不得传递 `--dangerously-bypass-approvals-and-sandbox`。
- 有 code-map JSON / SQLite 输入时，必须先生成 `Code Map Review Context`。
- 没有 code-map 输入时，必须输出 `code_map_status = not_provided` 或 `unavailable`；缺少 code-map 不阻塞 review，但必须降级系统级业务风险判断。
- code-map 查询结果不能单独产生 `CONFIRMED`、发布拦截或阻断结论；仍需当前源码、调用链、状态链、数据链、保护机制或测试证据。
- synthetic code-map 只能用于 selftest，不能作为真实项目事实。
- 必须先执行 `Knowledge Preflight`；知识库不可访问时输出 `knowledge_status = unavailable`，没有相关知识时输出 `knowledge_status = no_relevant_knowledge`。
- 当前 diff / 当前源码 / 当前测试优先于知识库；知识冲突必须输出 `knowledge_conflict`，不能用过期知识确认 finding。
- 禁止单点审查：任何 finding 都不能只凭 changed code 的一两行下结论。
- 没有调用链、状态链、数据链、资源链或保护机制检查时，不得输出 `CONFIRMED`。
- 业务正确性和运行风险必须分开审查。
- 每条 finding 必须包含入口、状态写入、风险决策、下游使用、保护机制和验证建议。
- verdict 只允许 `CONFIRMED`、`LIKELY_RISK`、`INCONCLUSIVE`、`NOT_APPLICABLE`。
- 每次审查必须输出 `knowledgeUsageLedger` 和 `knowledgeContributionProposals`。
- 知识贡献默认 `proposal-only`；未经用户授权和治理确认，不写长期知识库。
- 禁止把 secret、token、cookie、password、private key、raw log、trace、二进制内容或完整 terminal transcript 写入知识库或 Markdown-only context。
- worktree-adapter read-only scan 只能作为隔离读取和 evidence collection 辅助；不得自动 merge、commit、push 或恢复旧 worktree scheduler。
- reviewer context 保持 fresh-minimal：task spec、diff summary、changed files、acceptance matrix、validation results、known risks 和 evidence links；不塞完整聊天历史、worker reasoning 或 raw logs。

## 标准流程

1. Review Target：确认目标是 local diff、branch diff、commit、PR、用户提供 diff 或指定文件集合。
2. Code Map Preflight：读取用户显式提供的 code-map JSON / SQLite，运行 query-node / impact / behavior，生成 `codeMapReviewContext`；没有输入时记录 `code_map_status` 和降级规则。branch / commit / tag / PR / commit range review 可先用 `wuyong-runtime-foundation.worktree-adapter` read-only scan 或 lightweight git diff mode 取得隔离 evidence。
3. Knowledge Preflight：基于 `codeMapReviewContext`、changed files、symbols、API、状态字段、业务词和依赖名查询知识库，并产出 `knowledgeUsageLedger`。
4. Change Intent：识别改动的业务目标、技术目标、非目标和风险假设。
5. File Role Map：说明改动文件在系统中的职责、调用方、下游消费者和资源边界。
6. Impact Surface：结合 code-map 查询结果与当前源码，追踪调用链、状态链、数据链、资源链、测试链和保护机制。
7. Review Evidence Chain：每条 finding 必须引用 `codeMapReviewContext` 或说明 code-map unavailable / not applicable，并连接到真实代码路径、行号、下游使用点和可复跑验证。
8. Risk Analysis：分别审查业务正确性、运行时行为、资源生命周期、并发/重试/idempotency、descriptor/metadata 语义变化。
9. Verdict：按证据强度降级；证据不足时写 `LIKELY_RISK` 或 `INCONCLUSIVE`，不得包装成 confirmed。
10. Knowledge Contribution：输出 `knowledgeContributionProposals`，区分 `verifiedFacts`、`assumptions` 和 `notKnowledge`。
11. Final Selfcheck：确认没有单点 finding、没有未核验知识、没有 raw evidence 泄漏、没有越权完成声明。

## 按需读取

- `references/senior-global-code-review.md`：真正执行全局代码审查时读取；包含 Knowledge Preflight、verdict 降级、finding schema、知识贡献和质量底线。
- `scripts/codex_review.py`：需要复用原 closeout Codex review helper 时读取；支持 `--mode auto|local|branch|commit`、`--base`、`--commit`、`--dry-run`、`--json`、`--parallel-tests` 和显式 yolo gate。
- `scripts/code_map_review_context.py`：存在显式 code-map JSON / SQLite、changed-node 或 behavior 查询条件时读取；输出 `codeMapReviewContext`、`code_map_status`、`codeMapQueries`、`codeMapGaps` 和 `reviewDowngradeRules`。
- 项目 `AGENTS.md` / README / 架构文档：需要确认项目规则、业务边界或验证命令时读取。
- `review-context.json`、`review-knowledge/`、`KNOWLEDGE_ROOT`：存在且被授权读取时用于 Knowledge Preflight。

## 交付与验证

最终审查报告必须包含：

- review target 和 changed files
- `codeMapReviewContext`
- `code_map_status`
- `codeMapQueries`
- `codeMapGaps`
- `reviewDowngradeRules`
- `knowledgeUsageLedger`
- change intent、file role map、impact surface
- findings，且每条 finding 有 verdict、证据链、影响面、验证建议和修复方向
- `inconclusiveItems` 和 `notApplicableItems`
- `knowledgeContributionProposals`
- verification / selfcheck 结果

最低自检：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/self-test.sh
python3 scripts/run_codereview_selftest.py
python3 scripts/validate_skill_capabilities.py --schema --sync
python3 scripts/run_trigger_eval_selftest.py
```
