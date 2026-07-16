---
name: wuyong-closeout-sync
description: 持久化 Managed Workflow、publish 或 knowledge route 的内部收尾同步能力；普通 Direct Execution 不加载。
---

# wuyong-closeout-sync

`wuyong-closeout-sync` 是持久化 Managed Workflow、publish 或 knowledge 路径的内部收尾能力。普通 Direct Execution 不加载它，也不要求 closeout artifact。它不是公开入口。

## 优先入口

- 同步矩阵：`references/sync-matrix.md`
- Agent memory 策略：`references/agent-memory-policy.md`
- 收尾路由：`references/closeout-routing.md`
- Context compression 策略：`references/context-compression-policy.md`
- 收尾报告模板：`templates/closeout-sync-report-template.md`
- 文档同步提案模板：`templates/docs-sync-proposal-template.md`
- 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`

## 核心约束

- 这是按需内部收尾能力，不是公开入口。
- 公开入口仍然只有 `wuyong-task-wizard`。
- 不新增主菜单项。
- 先盘点，再在用户原始授权和 allowed paths 内同步。
- 只有本 module 被 Managed/publish/knowledge route 加载时才生成 closeout sync report。
- 所有用户可见输出默认必须使用简体中文，包括 closeout sync report、docs sync proposal、状态、blocked reason 和最终摘要。只有专有名词以及必须保真的代码标识符、路径、命令、API 名称、字段名、用户原文引用和 raw evidence excerpt 可以保留原文；用户未明确要求英文时，不得输出英文生成性说明。
- 必须区分 README / docs / AGENTS.md / CONTEXT_ROOT / ARTIFACT_ROOT / KNOWLEDGE_ROOT。
- raw evidence 不得写入 Markdown-only context。
- observational context compression 只能把压缩 Markdown 摘要写入 `CONTEXT_ROOT`；raw terminal / worker / test output 必须留在显式 `ARTIFACT_ROOT`。
- closeout 不能只做最终盘点；必须检查本阶段每一次任务产出是否已有 Runtime Output Sync Gate 判定：授权写入时检查 `CONTEXT_ROOT` 的 `runtime-output-ledger.md` / run `runtime-output-sync.md`、`ARTIFACT_ROOT` 的 `artifact-manifest.json`、`CONTEXT_ROOT` proposal artifact 和可选 `KNOWLEDGE_ROOT` proposal index / metadata；只读或未授权时检查 planned paths、`runtime_output_sync_status: not_persisted_readonly` / `blocked` 和 blocked reason。
- closeout 即使不写知识库，也必须输出 `Knowledge Sink Status`。如果当前 profile 缺少 `KNOWLEDGE_ROOT`，必须输出 `knowledge_sink_status=missing_root` 或 `blocked`、`knowledge_proposal_blocked_reason=KNOWLEDGE_ROOT missing in current CODEX_HOME profile`；如果 `CONTEXT_ROOT` 缺失且无法写 context proposal，必须输出 `context_proposal_blocked_reason`。不得把 missing / proposal-only 写成 synced、pass 或 verified。
- Closeout Sync 在 Final Summary 前必须执行 Token / Context Savings Metrics Gate；如果存在 `CONTEXT_ROOT`、`runtime-output-ledger.jsonl`、`runtime-output-ledger.md`、compression event log 或 task/run ledger，必须调用或等价执行 `python3 scripts/token_savings_closeout_gate.py --context-root <CONTEXT_ROOT> --task <task_no> --format json`。
- Token / Context Savings Metrics Gate 是强制 closeout 规则；Closeout Sync Report 必须列出 `token_metric_status: unavailable / not_needed / metadata-only / blocked`、`metric_source`、`commands_observed`、estimated input / output / saved tokens、`savings_pct`、`preserved_due_to_error_count`、`uncovered_big_output_count` 和 `artifact_missing_count`。没有 ledger 但有当前 turn metadata / `--observed-command` 时必须输出 `not_needed` 和 `commands_observed`；既没有 ledger/event-log，也没有可计数 metadata source 时才输出 `unavailable`；不能静默省略。
- Token / Context Savings Metrics Gate 只能统计本地 metadata-only 估算 token savings，不代表模型真实账单 token；不得联网、不得 telemetry、不得默认读取 raw artifact body。错误保真优先于 token saving；存在 `preserved_due_to_error` 时必须披露 `preserved_due_to_error_count`，需要 full output 时仍通过 `ARTIFACT_ROOT` raw artifact link 恢复。
- closeout 不只是最终检查文档同步，还必须检查本轮所有大输出、测试、build、browser、worker / sub-agent result、artifact listing 和 terminal transcript 是否经过 TACO / RTK observation。缺少 `token_savings_ledger` 但本轮存在这些 noisy outputs 时，必须标记 `needs-review` / `blocked`，不能静默通过。
- 如果 `compression_status=compressed` 但 raw artifact link 缺失，Closeout Sync 必须 `blocked`。如果 `compression_status=preserved_due_to_error`，必须披露 `preserved_due_to_error_count`，并说明错误保真优先于 token saving。
- 如果 `token_metric_status=unavailable`，必须说明原因是没有 `CONTEXT_ROOT`、没有 ledger、没有 compression event、路径未授权，或其他具体 blocked / unavailable reason。
- 所有进入 `CONTEXT_ROOT` 或 `KNOWLEDGE_ROOT` proposal 的内容必须先经过 TACO-inspired cleaning / 脱敏 / compression status 标记；没有 TACO 清洗状态的产出必须标为 `blocked` 或 `needs-review`。
- RTK-inspired observation helpers 是内部 closeout 检查对象，不是公开入口。gain 统计只读本地 event metadata，不联网、不 telemetry；rewrite planner 只能 suggest；`scripts/wuyong_observe.py` wrapper 只能显式调用，并且必须受 Policy Decision / Resume Gate 约束。
- Closeout 前必须执行 Fresh Context Review：重读当前 README / AGENTS / docs 规则、task / run / handoff、最新 diff summary 和 evidence links；review 不默认加载完整聊天历史、worker reasoning 或 raw logs。
- Closeout report、handoff、docs sync proposal、knowledge proposal 和 review summary 必须通过 Communication Artifact Gate：有结论、证据链接、已知风险、开放问题和下一步用户决策；过长 AI longform 先压缩或链接。
- docs write、knowledge promotion、commit / push package 纳入前必须通过 Human Ownership Gate；owner 未审阅 diff / tests、不能解释文件或范围不清时只能 `needs_user_decision` / `blocked`。
- 不吸收 RTK hook install、telemetry、auto rewrite default 或 Rust CLI 产品形态。
- compression is not deletion；压缩摘要必须保留 raw artifact link；错误保真、exit code、stderr/stdout 语义和 full-output recovery 优先于 token saving。
- KNOWLEDGE_ROOT 默认只生成 proposal，不直接写入。
- 如果本阶段包含 commit / push / 发布请求，closeout 必须输出 Publish Package Gate：确认 runtime output sync、artifact/context/knowledge proposal 状态、Change Impact Review、Verification Gate 和提交包边界；用户明确要求 commit、push 或 commit-and-push 时，该指令本身就是对应动作授权，不要再要求重复编号确认。只有范围不清、未明确同时授权 commit 与 push、提交包包含未授权路径或危险动作时，才请求最小补充确认。`ARTIFACT_ROOT` raw evidence 不自动提交，`CONTEXT_ROOT` / `ARTIFACT_ROOT` / `KNOWLEDGE_ROOT` 只有已授权且位于 allowed paths 的 repo-local 文件可进入提交包。
- 敏感资料不得写入未授权 GitHub、未授权 context 或未授权知识库。
- 用户原始 repo-scoped 工程请求已覆盖的文档改动不重复确认；明显超范围破坏性改写才请求最小确认。
- 不允许把历史上下文误删。
- 不允许把未验证事实写入 verified knowledge。
- 必须区分 updated / unchanged / needs-review / blocked。

## Final Output Persistence Gate（仅持久化任务）

只有 task-context/workflow persistence 已启用、用户明确要求保存上下文，或最终交付物本身要求归档时，Closeout Sync 才在 Final Summary 前执行 `Final Output Persistence Gate`。

检查项：

- `required_context_files`: run summary、run `resume-packet.md`、`artifact-links.md`、`evidence-manifest.md`、`runtime-output-ledger.md` 或 `runtime-output-ledger.jsonl`、run `runtime-output-sync.md`、`closeout-sync-report.md`。
- `required_artifact_files`: 最终交付物副本或可审计 artifact link，以及可读 artifact manifest；JSON manifest 因本机环境不可读时，必须退回 Markdown manifest，并记录原因。
- `final_output_artifact_copies`: 列出每个最终交付物的 artifact path / source path / sha256 / manifest status。
- 普通 Direct Execution 未分配 6 位任务编号是正常 `not-required`，无需 project-local task_id/run_id。
- 若上述任一项缺失，`closeout_sync_gate_status=blocked|partial`、`final_response_allowed: false`，Final Summary 只能说明缺口和 planned paths，不能声称 done / completed / verified。

## 标准流程

1. Closeout Intake
   确认本阶段完成内容、修改范围、证据、context、knowledge 目标。

2. Inventory
   只读枚举 README.md、AGENTS.md、CLAUDE.md、docs/、CONTEXT_ROOT 相关 summary/handoff/manifest、KNOWLEDGE_ROOT proposal。

3. Change Impact
   根据本轮变更判断哪些文档层需要更新。

4. Split by Audience
   README/docs 面向人类和下游。
   AGENTS.md/CLAUDE.md 面向 agent。
   CONTEXT_ROOT 面向过程上下文。
   KNOWLEDGE_ROOT proposal 面向长期知识。

5. Proposal or Update
   原始工程请求已授权且路径明确时直接更新允许范围内的 Markdown；知识 promotion 继续 proposal-first。

6. Evidence Check
   确保证据只以 manifest / artifact links 进入 Markdown。

7. Context Compression Check
   检查 terminal / worker / test / artifact listing 大输出是否为 `not_needed`、`compressed`、`preserved_due_to_error`、`needs_full_output` 或 `blocked`；如有 `need_full_output` 或 error/failure，必须链接 raw artifact，不得把压缩摘要单独作为验收证据。

8. Token / Context Savings Metrics Gate
   调用 `python3 scripts/token_savings_closeout_gate.py --context-root <CONTEXT_ROOT> --task <task_no> --format json` 或等价逻辑，只读取 metadata / ledger，输出 `token_metric_status`、指标来源、估算 token、异常计数、估算说明和隐私策略。缺少 ledger 但有当前 turn metadata / `--observed-command` 时输出 `not_needed` fallback；既没有 ledger/event-log，也没有可计数 metadata source 时输出 `unavailable`；有 ledger 但无 compression events 时输出 `not_needed`；解析失败或权限 / 路径异常时输出 `blocked`；不得省略用户可见指标块。

9. Runtime Output Sync Check
   检查每一次任务产出是否完成 context / artifact / knowledge proposal 判定；授权写入时要求 context ledger / sync、artifact manifest、raw artifact link、proposal artifact 或 authorized knowledge proposal index / metadata。只读或未授权时必须有 planned paths 和 blocked reason。缺少 TACO / RTK observation 状态、gain metadata 越权、rewrite planner 非 suggest-only、wrapper 未经显式 gate，或只有 raw body 没有 compressed summary 时，标为 blocked / needs-review。

10. Context Intelligence Closeout
   调用 `scripts/context_intelligence_runtime.py closeout` 或等价逻辑，只读汇总 `TASK_CONTEXT_ROOT/shared-memory/` metadata：Compression Summary、Shared Memory Summary、Evidence Compression Gate、Recall Status、Correction Proposals 和 Completion Decision。不得读取 raw artifact body。

11. Knowledge Sink Check
   输出 `Knowledge Sink Status`：有 correction / reusable finding / stable rule candidate 时列出 candidate_count 和 proposal / blocked reason；缺 `KNOWLEDGE_ROOT` 或 `CONTEXT_ROOT` 落点时不得静默丢弃候选；没有稳定可复用知识候选时输出 `knowledge_sink_status=not_needed` 和 reason。`verified_write_performed` 默认必须是 `false`，真实 promotion 需要用户确认和治理通过。

12. Communication Artifact / Human Ownership Gate
   检查最终 summary、handoff、review request、docs proposal 和 publish summary 是否可审查、证据链接完整、风险和待决定事项明确；涉及写 docs、knowledge promotion、commit、push 或 publish 时确认 owner 能解释变更、验证、风险和回滚 / 下一步。

13. Publish Package Gate
   只有本阶段涉及 commit / push / 发布请求时启用；检查提交包只包含已授权 allowed paths，raw evidence 未被自动加入，context/artifact/knowledge proposal 状态已披露，且明确 commit / push 指令已被记录为对应动作授权；范围不清时再请求补充确认。

14. Final Summary
   输出 closeout sync report。

## 收尾写入确认（仅缺失授权或高风险时）

如写入已包含在用户原始 repo-scoped 工程请求中，可直接更新相关 README、AGENTS.md、CLAUDE.md 或 docs；只有 KNOWLEDGE_ROOT、仓库外路径或高风险扩展才需要最小确认：

```text
请选择收尾写入方式：

1. 只输出收尾报告，不写文件
   适合你先人工确认。

2. 同步任务运行记录
   写 CONTEXT_ROOT runtime-output-ledger / run summary / handoff / evidence manifest，更新 ARTIFACT_ROOT artifact-manifest，并生成 KNOWLEDGE_ROOT proposal-only 记录；不直接写 verified knowledge。

3. 生成文档同步 proposal
   不直接改 README / AGENTS.md / docs，只列建议。

4. 允许更新项目 Markdown
   仅在尚未由原始请求授权的 allowed paths 内更新 README / AGENTS.md / docs。
```

## 输出状态

每个候选文件或同步目标必须标记为：

- `updated`：已在用户授权范围内更新。
- `unchanged`：已检查，不需要更新。
- `needs-review`：发现可能过期或冲突，但需要人工确认。
- `blocked`：路径、权限、安全边界或证据不足，不能写入。

## Context Compression Status

Closeout Sync Report 必须列出 `compression_status`：

- `not_needed`：本轮没有需要压缩的大输出。
- `compressed`：已生成 compressed observation Markdown，且 raw artifact link 存在。
- `preserved_due_to_error`：检测到错误、失败、traceback、fatal、permission denied 或 no such file，正文未压缩。
- `needs_full_output`：用户或 agent 表示压缩隐藏了关键信息，需要读取 raw artifact。
- `blocked`：缺少 artifact、路径未授权或存在敏感材料风险。

Closeout Sync Report 还必须列出 observation helper gate：

- `gain_metadata_status`：not_needed / metadata-only / blocked；不得联网、不得 telemetry。
- `rewrite_plan_status`：not_needed / suggested / not_applicable / blocked；不得自动执行。
- `explicit_wrapper_status`：not_needed / explicit-approved / blocked；不得作为 hook、默认 rewrite 或隐藏执行层。
- `error_fidelity_status`：preserved / needs_full_output / blocked；优先于 token saving。

## Token / Context Savings Metrics Gate

Closeout Sync Report 必须列出 `token_metric_status`：

- `unavailable`：没有 context root、event log、runtime ledger，且没有当前 turn metadata / `--observed-command`；必须说明 `unavailable_reason`。
- `not_needed`：有 ledger 但没有 compression / token savings metadata events，或没有 ledger 但有当前 turn metadata / `--observed-command` 可计数命令。
- `metadata-only`：已从本地 metadata / ledger 汇总估算指标，且未读取 raw artifact body。
- `blocked`：解析失败、权限 / 路径异常、或 gate 无法安全读取 metadata；必须说明 `blocked_reason`。

Closeout Sync Report 必须同时列出：

- `metric_source`、`commands_observed`。
- `estimated_input_tokens`、`estimated_output_tokens`、`estimated_saved_tokens`、`savings_pct`。
- `preserved_due_to_error_count`、`uncovered_big_output_count`、`artifact_missing_count`。
- `estimate_note: estimated tokens = ceil(chars / 4); this is not an exact tokenizer`。
- `privacy_policy: metadata-only, telemetry disabled, network not used, raw artifact body not read by default`。
- `blocked_reason` / `unavailable_reason`。

## Knowledge Sink Status

Closeout Sync Report 必须列出：

- `knowledge_sink_status`: missing_root / not_needed / proposal_written / blocked / needs_review。
- `knowledge_root`、`knowledge_root_source`、`current_profile_codex_home`、`current_task_context_root`、`root_defaults_status` 和 `profile_split_detected`。
- `context_root`、`context_root_status`、`context_proposal_path`、`knowledge_root_proposal_path`。
- `knowledge_candidate_count`、`verified_candidate_count`、`assumptions_count`、`not_knowledge_count`。
- `proposal_written`、`verified_write_performed=false`、`promotion_requires_user_confirmation=true`。
- `blocked_reason` 和 `next_safe_action`。

缺少 `KNOWLEDGE_ROOT` 时不得说 synced / pass；没有候选时输出 `not_needed`；已写 proposal 时只能说 proposal_written，不能声称 verified knowledge 已写入。

## 按需读取

- 需要判断变更影响时读取 `references/sync-matrix.md`。
- 需要判断 Codex / Claude memory 写入边界时读取 `references/agent-memory-policy.md`。
- 需要把 wizard 分支映射到 closeout 动作时读取 `references/closeout-routing.md`。
- 需要检查 observation compression 状态、`need_full_output` 或 raw artifact link 时读取 `references/context-compression-policy.md`。
- 需要输出标准报告时使用 `templates/closeout-sync-report-template.md`。
- 需要只生成文档更新建议时使用 `templates/docs-sync-proposal-template.md`。

## 交付与验证

最终输出必须包含 Closeout Sync Report，列出本阶段完成内容、实际改动、证据与 artifact、已检查文件、需要更新和不需要更新的文档、CONTEXT_ROOT 更新、KNOWLEDGE_ROOT proposal、blocked items，以及是否需要用户编号确认。

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-closeout-sync/scripts/self-test.sh
python3 scripts/run_closeout_sync_selftest.py
```

Windows 11 验证：

```powershell
powershell -ExecutionPolicy Bypass -File .\wuyong-closeout-sync\scripts\self-test.ps1
py -3 scripts\run_closeout_sync_selftest.py
```
