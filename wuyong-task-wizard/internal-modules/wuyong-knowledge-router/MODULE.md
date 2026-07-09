---
name: wuyong-knowledge-router
description: 当用户需要判断任务产出应写入上下文摘要、证据 manifest、artifact 目录、长期知识库提案或不应沉淀时使用，尤其用于区分稳定知识和任务过程材料。
---

# wuyong-knowledge-router

`wuyong-knowledge-router` 负责把任务产出路由到正确位置。

## 优先入口

- 知识提案模板：`templates/knowledge-update-proposal/template.md`
- 证据模板：`templates/evidence-manifest/template.md`
- 集群说明：`WUYONG_SKILL_CLUSTER.md`

## 核心约束

- `CONTEXT_ROOT` 只放 Markdown 摘要、handoff、run summary、evidence manifest 和 artifact links。
- `ARTIFACT_ROOT` 放 raw logs、截图、trace、JSON、录屏、二进制证据和 Worker 原始输出。
- observational context compression 路由必须保持 raw -> `ARTIFACT_ROOT`、compressed observation -> `CONTEXT_ROOT`、stable reusable rule -> `knowledge-update-proposal`。
- 每一次任务产出都必须路由到 runtime output record：过程记录进 `CONTEXT_ROOT` 的 `runtime-output-ledger.md` / run `runtime-output-sync.md`，raw evidence 进 `ARTIFACT_ROOT` manifest，可复用结论进 `KNOWLEDGE_ROOT` proposal-only 记录或 blocked reason。
- 写入 `CONTEXT_ROOT` 或 `KNOWLEDGE_ROOT` proposal 前必须经过 TACO-inspired cleaning / redaction / compression status 标记；未清洗或无法追溯 raw artifact 的产出不得写成 verified 结论。
- compression is not deletion；压缩摘要不能替代 raw artifact。
- `KNOWLEDGE_ROOT` 默认只读，长期知识必须先生成 `knowledge-update-proposal`，除非用户明确授权直接写入。
- `sensitive material` 不得写入未授权 GitHub、未授权 `codex_context` 或未授权知识库。
- 默认不直接写长期知识库，只生成 proposal，除非用户或更强执行模式明确授权。
- 原始日志、截图、trace、JSON 和二进制材料不写入 Markdown-only context。
- 未验证假设不能写成知识。
- secret、token、账号密码、cookie、私钥不得进入知识库或上下文。

## 标准流程

1. 将材料分类为 `CONTEXT_ROOT`、`ARTIFACT_ROOT`、`KNOWLEDGE_ROOT` proposal、discard 或 blocked。
2. 检查 TACO 清洗状态、redaction status、raw artifact link 和 compression feedback。
3. 检查是否有证据和可复用价值。
4. 对长期知识输出 `knowledge-update-proposal`，并标注 confidence。
5. 对任务过程输出 context 摘要、handoff、runtime-output-ledger 记录或 compressed observation Markdown。
6. 对原始证据输出 manifest 链接，不内嵌大段原文。
7. 对 compression rule 新增或修改只生成 proposal；confidence below threshold 的规则应禁用，不进入默认加载。

## Context Compression Routing

- raw terminal / worker / test output、browser artifact listing full output、trace、HAR、screenshot、视频和 JSON payload：`ARTIFACT_ROOT`。
- compressed observation Markdown、compression status、applied rule IDs、artifact links：`CONTEXT_ROOT`。
- 稳定复用的 `CompressionRule`、seed rule 调整、confidence / complaint 经验：默认 `knowledge-update-proposal`。
- 如果出现 `compression_feedback: need_full_output`，当前摘要标为 `needs_full_output`，后续判断必须读取 raw artifact 或声明 evidence gap。

## 交付与验证

最终输出必须说明每类材料的去向、依据、证据路径、未验证项和禁止写入项。
