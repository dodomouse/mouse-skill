---
name: wuyong-codereview
description: Review 的 Wuyong 治理桥：优先委派 Superpowers review 方法，保留 Code Map、Knowledge Preflight、全局影响证据链与 verdict 降级。
---

# wuyong-codereview

review 请求/反馈方法优先使用 `superpowers:requesting-code-review` 或 `superpowers:receiving-code-review`，由 `wuyong-external-capability-adapter` 解析；不可用时保留本 module 的 legacy fallback。

## Wuyong 保留职责

- reviewer context 固定 fresh-minimal：spec、diff summary、changed files、acceptance matrix、validation、risks、evidence links。
- 有 code-map JSON/SQLite 时生成 `codeMapReviewContext`；没有时记录 `code_map_status=not_provided|unavailable` 并降级。
- Knowledge Preflight 产出 `knowledgeUsageLedger`；当前代码/测试优先于知识，冲突标记 `knowledge_conflict`。
- finding 必须跨调用链、状态链、数据链、资源链、测试链或保护机制建立证据，不能只凭单行 diff。
- verdict 只允许 `CONFIRMED|LIKELY_RISK|INCONCLUSIVE|NOT_APPLICABLE`；证据不足必须降级。
- `knowledgeContributionProposals` 仅 proposal-first，不自动写长期知识库。
- raw logs、trace、transcript、二进制和敏感信息只写 `ARTIFACT_ROOT` 或直接排除。
- advisory review 不能替代 Verification Gate、Human Ownership Gate 或 Publish Package Gate。

## 调用合同

1. Wuyong 先确认 review target、Path Boundary 和 evidence inputs。
2. adapter 生成 requesting/receiving review MethodInvocation。
3. provider 负责通用 review method；Wuyong 负责 code-map/knowledge/evidence/verdict 投影。
4. provider 缺失时启用 legacy fallback，保持原 structured finding 字段。

## 权限边界

provider 和 legacy fallback 不得扩大读取、写入、凭据、Git 或发布授权；review 不自动改代码、不创建 branch/worktree、不 commit、不 push。

## 按需读取

- `references/senior-global-code-review.md`：Code Map、Knowledge 与 finding schema。
- `scripts/codex_review.py`：只在已有授权范围内构造 review target；默认不使用 yolo。
- `scripts/code_map_review_context.py`：结构化 code-map intake。

## 验证

```bash
bash wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/self-test.sh
python3 scripts/run_codereview_selftest.py
```
