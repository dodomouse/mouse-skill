---
name: wuyong-correction-memory
description: 当用户指出 Codex 的错误、误解、越权、重复犯错、路径猜测、漏读上下文、验证不足或错误执行策略时，捕获为纠错记忆，并在 wuyong-task-wizard 启动、规划、执行、验证和收尾前召回避免复犯。
---

# wuyong-correction-memory

`wuyong-correction-memory` 是 Wuyong Skill Cluster 的内部纠错记忆与 self-improving 记录能力。它不作为公开入口；用户仍然只需要使用 `$wuyong-task-wizard`。

## 定位

- 捕获用户明确指出的 Codex 错误、误解、越权、漏读上下文、路径猜测、重复犯错、验证不足、错误总结或错误执行策略。
- 统一记录 correction、command/tool error、feature request 和 task reflection，形成“用户纠正 -> 错误记录 -> 经验沉淀 -> 分层记忆 -> 任务前加载 -> 任务后反思 -> 规则晋升”闭环。
- 默认使用 `TASK_CONTEXT_ROOT/self-improving/`，不强制创建 `.learnings/`，不写全局 memory。
- 在下一次 `wuyong-task-wizard` 启动、任务规划、执行、验证和 closeout 前召回相关 correction memory，生成 Avoidance Checklist。
- 对每条 correction 执行 Skill Defect Assessment：判断它是一次性执行失误、项目规则缺口，还是 `wuyong-*` skill / prompt pack / routing matrix / selftest 本身缺陷。
- 通过 `wuyong-knowledge-router`、`wuyong-knowledge-distiller` 和 `wuyong-closeout-sync` 判断 correction candidate 应 discard、保留在 current-run context、进入 project correction ledger、生成项目 `AGENTS.md` proposal、生成 `KNOWLEDGE_ROOT` proposal，或建议更新 skill / routing matrix / selftest。
- 如果 correction 指向 skill 本身问题，必须输出 Aiskill Update Suggestion，给出建议更新的 skill、文件、selftest 和验证命令，让用户决定是否回到 `aiskill` 仓库更新该特性。
- closeout 必须输出 Correction Improvement Proposal，说明 correction_candidate、related_skill、recurrence_risk、should_update_skill、proposed_target、aiskill_update_suggestion 和 user_confirmation_needed。
- correction memory 不等于 raw complaint。只有可复用、可验证、会导致复犯风险的纠错才可沉淀。
- gotchas 是 lightweight regression memory：只记录真实 mistake、correction、rework、verification failure 或 policy/routing miss 形成的旧坑。
- 普通总结、外部文章观点或 closeout 感想不能直接变 gotcha；必须有真实失败证据、avoidance_rule 和 evidence_required。
- gotchas 默认进入 current-run 或 project proposal。真实长期写入仍需 closeout confirmation 和用户授权。

## 外部 benchmark 吸收原则

- 借鉴 self-improvement 类 skill 的 ledger、structured entry、correction trigger、promotion、duplicate / recurrence、review-before-major-task 和 optional hook reminder 思想。
- 借鉴 extract-learnings 的质量门：只从真正 mistakes、corrections、rework、重复犯错或违反已确认规则中提取 future directive；忽略第一次就做对的事情、正常需求演进和一次性澄清。
- 不复制 self-improvement、extract-learnings、error-logging、memory-protocol 或 Reflect MCP 的第三方源码、脚本、hooks、目录结构或专有路径。
- 外部互联网 skill 只记录来源、链接和安装命令；本仓只保留 `wuyong-*` 自维护源码。
- OpenClaw workspace、`.learnings/`、全局 hook、`CLAUDE.md`、`SOUL.md`、`TOOLS.md` 等外部假设只能作为参考说明，不作为默认 Wuyong 落点。

## 优先入口

- Benchmark 吸收：`references/benchmark-absorption.md`
- 捕获策略：`references/correction-capture-policy.md`
- 召回策略：`references/recall-policy.md`
- promotion 策略：`references/promotion-policy.md`
- Self-improving 分层记忆：`references/self-improving-memory.md`
- 分类法：`references/correction-taxonomy.md`
- Gotchas ledger：`references/gotchas-ledger.md`
- correction entry 模板：`templates/correction-entry-template.md`
- error entry 模板：`templates/error-entry-template.md`
- feature request 模板：`templates/feature-request-entry-template.md`
- reflection 模板：`templates/reflection-entry-template.md`
- Avoidance Checklist 模板：`templates/avoidance-checklist-template.md`
- promotion proposal 模板：`templates/correction-promotion-proposal-template.md`
- gotcha entry 模板：`templates/gotcha-entry-template.md`
- 工具：`scripts/tool.py`
- 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`

## 核心约束

- 不是公开入口，不新增 `wuyong-task-wizard` 主菜单项，不要求用户记住或选择 `wuyong-correction-memory`。
- 默认不直接写 `KNOWLEDGE_ROOT`。
- 真实写 `AGENTS.md`、`README.md`、docs、`CONTEXT_ROOT` 或 `KNOWLEDGE_ROOT` 前，必须使用中文编号选项等待用户确认。
- 不直接写全局 `~/.codex/AGENTS.md`，除非用户明确编号授权。
- Codex 没有独立全局 memory 文件系统；项目级持久规则优先项目 `AGENTS.md` 或 knowledge proposal。
- 敏感资料不得写未授权 GitHub、未授权 context、未授权知识库或未授权长期 memory。
- 不把 raw evidence、截图、trace、日志、JSON、cookie、token、password、private_key、secret 或敏感资料原文写入 Markdown-only context 或长期记忆。
- 不把未验证纠错写成 verified knowledge；必须区分 verified、assumptions、not-knowledge 和 review_required。
- 用户纠错即时触发时，不争辩、不防御；先承认 correction item，更新当前理解，分类并立即应用到当前任务。
- 如果类似 correction 已存在，更新 recurrence_count、last_seen、priority 或 see_also，而不是重复创建大量相同规则。
- hook reminder 只能作为可选说明；默认集成方式是 `wuyong-task-wizard` 内部 preflight recall。
- 所有写入 `self-improving/` 的内容必须经过脱敏；不能记录 token、password、cookie、Authorization header、private key、完整私密连接串、raw terminal transcript 或完整调试日志。
- HOT `memory.md` 必须短小，默认加载；WARM `projects/` / `domains/` 按项目和领域匹配加载；COLD `archive/` 默认不加载。
- 同类 correction 重复出现 `>= 2` 次只生成项目级规则候选；重复出现 `>= 3` 次只生成 HOT 候选。真实晋升仍需 proposal-first 和用户编号确认。
- `corrections.md` 只保留最近 50 条核心 correction；更旧条目归档到 `archive/`，不得静默删除。
- 对上下文智能相关失败，默认使用 `wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/context_correction_proposal.py` 生成 proposal：压缩后缺关键细节、用户指出“你漏看了原文”、用户指出“这个不能压缩”、子 Agent 重复读同一批文件、代码审查漏掉上下游、resume 加载过多或漏掉关键上下文。
- context correction proposal 默认写入 `TASK_CONTEXT_ROOT/self-improving/corrections.md` 或 `feature-requests.md`；不得直接修改项目 `AGENTS.md` 或任何 `SKILL.md`。

## 标准流程

1. Init：确认或初始化 `TASK_CONTEXT_ROOT/self-improving/`，创建 `memory.md`、`corrections.md`、`errors.md`、`feature-requests.md`、`reflections.md`、`index.md`、`projects/`、`domains/` 和 `archive/`。
2. Capture：当用户使用明确纠错语句，或指出 Codex 行为错误、需要未来避免复犯时，先更新当前理解，整理 correction candidate。
3. Error Log：命令、工具、测试、依赖或环境失败时，记录到 `errors.md`，只保留脱敏、截断后的症状、上下文、诊断和建议修复。
4. Feature Log：用户提出长期能力诉求时，记录到 `feature-requests.md`；一次性任务需求不写入。
5. Skill Defect Assessment：对 correction 检查是否暴露 `wuyong-*` skill 规则缺陷、prompt pack 缺口、routing matrix 漂移、capability metadata 漏项或 deterministic selftest 缺失；如果是，生成 Aiskill Update Suggestion，不只写 memory。
6. Gotcha Gate：只有真实 mistake / correction / rework / verification failure 可生成 gotcha candidate；普通总结必须 discard 或留作 reflection。
7. Reflection：重要任务结束时记录 task reflection，检查 correction、error、新约束、可复用经验、晋升候选、回归检查和文档/skill 更新需求。
8. Recall：在 `wuyong-task-wizard` 启动、进入执行前、bugfix、takeover、long task、full execution、写 root 或 closeout 前，检索当前项目、task type、skill route 相关 correction memory 和 self-improving HOT/WARM 摘要。
9. Avoid：把 relevant corrections / gotchas 转成 Avoidance Checklist，并在规划、执行、验证和 closeout 中作为 active guardrail；如果没有相关 correction，写 `none found`，不要捏造。
10. Promote：closeout 时把可复用、可验证、跨会话有价值的 correction / gotcha 生成 promotion proposal，候选目标包括 current-run context、project correction ledger、project `AGENTS.md`、`KNOWLEDGE_ROOT` proposal、HOT memory 或 skill update proposal。
11. Context Compression Proposal：closeout 汇总上下文智能失败经验，输出是否建议新增 CompressionRule、是否建议调整 context-budgeter 策略、是否建议写入 `AGENTS.md` / `SKILL.md`；真实写入前必须等待用户确认。
12. Discard：对一次性抱怨、正常需求变化、临时偏好、不可验证猜测、过度具体场景、含敏感原文或无复犯风险的材料，明确 discard，不写长期记忆。

## Capture / Recall / Avoid / Promote / Discard

Stage keywords for automated checks: capture / recall / avoid / promote / discard.

### Capture

- 触发语包括中文：“你错了”、“不是这个意思”、“下次不要”、“又犯了”、“不要再”、“记住”、“以后遇到这种情况”、“为什么又停下来了”、“不要每次都让我继续”。
- 额外中文触发语包括：“不对”、“不是这样”、“我之前说过”、“以后不要这样”、“应该是”、“必须”、“不能”、“我偏好”、“为什么又”、“不要再”。
- 英文触发语包括：“No, that's wrong”、“Actually”、“You're wrong about”、“Don't do that again”、“Remember this”、“Next time”。
- 触发后先问自己：这是 Codex 被纠正，还是正常迭代？只有被纠正、返工、违反规则或重复犯错才成为 correction candidate。
- 同时判断：这是否暴露 `wuyong-*` skill 本身规则不清、路由错误、prompt pack 漏项、selftest 未覆盖或 capability metadata 漂移。如果是，必须进入 Skill Defect Assessment。

### Skill Defect Assessment

- 默认区分三类：`agent_execution_miss`、`project_rule_gap`、`skill_defect_candidate`。
- 出现以下信号时，标记 `skill_defect_candidate` 或 `review-required`：用户明确说 skill/规则/自检/路由/提示词有问题；同类错误重复出现；错误来自 `wuyong-task-wizard` 路由、habit、resume、policy、verification、evidence 或 closeout 契约缺口；现有 selftest 未能捕获该问题。
- 对 skill defect candidate 必须输出 Aiskill Update Suggestion，字段包含 related_skill、suggested_aiskill_changes、selftest_update_needed、suggested_commands、requires_user_confirmation。
- Aiskill Update Suggestion 默认是 proposal-only；除非用户明确要求修改 `aiskill`，不得自动改 repo-managed skill。

### Recall

- 每次 wizard preflight 只读召回相关 correction memory。
- self-improving preflight 只读加载 HOT `memory.md`、当前项目/领域 WARM、最近 high priority corrections 和 unresolved errors；COLD `archive/` 默认不加载。
- 召回不得替代当前仓库 README、AGENTS、root layout 或最新用户指令。
- 对 path-boundary、safety-boundary、verification-gap、evidence-gap、task-continuation 等高风险 correction，必须列为 active guardrail。

### Avoid

- 将 correction 转为 future_directive 和 active Avoidance Checklist。
- checklist 必须覆盖 current_task_checks、root_layout_checks、verification_checks、closeout_checks 和 recurrence_risk。

### Promote

- 默认只生成 proposal。
- 真实写入项目 `AGENTS.md`、README、docs、`CONTEXT_ROOT` 或 `KNOWLEDGE_ROOT` 前，必须等待用户编号确认。
- 如果 correction 暴露 skill 规则缺陷，生成 skill update proposal，而不是直接改长期 memory。
- 如果 correction 暴露 skill 本身缺陷，必须给用户一份可执行的 `aiskill` 更新建议：建议更新哪个 `wuyong-*` skill、哪些文件、需要补哪条 selftest、完成后运行哪些验证命令。
- 如果 correction 暴露 wizard 没启动 habit、没用 correction memory、没用 route skill、没验证就说完成、context resume 太重、raw evidence 路由错误、over-permission、缺少 Policy Decision、缺少 Runtime Trace、缺少 Verification Gate 或有 diff 但缺少 Change Impact Review，必须生成 skill update proposal、routing-matrix update proposal 或 selftest update proposal。
- 如果 correction 暴露恢复任务后没有先走 `wuyong-task-context` resume protocol、没有检查 lease、没有输出 Task Context Status、没有在执行前应用 active guardrails、没有把 no-touch paths 转成命令排除、没有写 checkpoint / run summary、没有刷新 resume-card / latest-run 或缺少 closeout footer，必须按 `resume-protocol-gap` 生成 skill update proposal 和 selftest update proposal。
- 如果 correction 暴露同一任务语境中用户后续只说“重启 / 跑测试 / 全部运行单元测试 / pytest / typecheck / 完整验收 / 继续 / browser 验证 / tmux 操作”等普通命令，而 Codex 未先使用 `wuyong-task-context preflight` 或 resume protocol、未输出 Task Context Status / Habit Re-Entry Gate / Correction Memory Status / Progress Status 就直接执行，必须按 `resume-protocol-gap` + `task-continuation` 生成 skill update proposal 和 selftest update proposal。
- 如果 correction 暴露验证命令被误判成简单终端命令，导致没有 `verification_command_guard_status`、没有可轮询验证计划、没有 30 秒进度节奏、没有残留 pytest/typecheck/build 进程检查、没有 evidence manifest 或没有 Verification Gate 就声称 pass/completed，必须同时按 `resume-protocol-gap` + `task-continuation` + `progress-cadence` + `verification-gap` 生成 skill update proposal 和 selftest update proposal。

### Discard

- 用户只是改变需求、补充新偏好、正常探索方案、第一次澄清模糊需求，或 correction 不可复用时，discard。
- 含 secret / token / cookie / password / private_key / 敏感资料原文时，必须脱敏或 discard。

## Correction 分类

- `path-boundary`：路径猜测、root 缺失、越权写入。
- `context-miss`：漏读 README / AGENTS / docs / prior summary。
- `execution-drift`：没有按已确认计划执行。
- `verification-gap`：未验证就声称完成。
- `evidence-gap`：证据不足、raw evidence 路由错误。
- `safety-boundary`：commit / push / delete / reset / secret / sensitive material 风险。
- `interaction-contract`：没有按编号选项、重复问已回答问题、停在错误位置。
- `task-continuation`：长任务没有按 gate -> recovery -> dispatch next 自动推进。
- `resume-protocol-gap`：编号任务恢复没有先完成 task-context resume、lease 检查、minimal bootstrap、Resume Execution Gate、no-touch 命令边界、checkpoint / resume-card / latest-run 同步或 closeout footer。
- `progress-cadence`：长等待、工具返回后或 full/lite habit 执行中没有按约 30 秒进度契约汇报。
- `knowledge-quality`：把假设写成知识、未区分 verified / assumptions / not-knowledge。
- `benchmark-gap`：没有吸收已指定外部参考的成熟设计。
- `other`：其他用户纠错。

## 按需读取

- `references/benchmark-absorption.md`：需要解释外部 benchmark 借鉴、Wuyong adaptation 或 no-vendor 边界时读取。
- `references/correction-capture-policy.md`：用户纠错、返工、重复犯错或指出错误策略时读取。
- `references/recall-policy.md`：wizard preflight、bugfix、takeover、long task、full execution 或 closeout 前读取。
- `references/promotion-policy.md`：需要判断 discard、current-run context、project ledger、project `AGENTS.md`、`KNOWLEDGE_ROOT` proposal 或 skill update proposal 时读取。
- `references/self-improving-memory.md`：需要初始化 memory root、执行 HOT/WARM/COLD 加载、记录 error / feature / reflection、运行 preflight / postflight 或解释脱敏规则时读取。
- `references/correction-taxonomy.md`：需要分类 correction area、severity 或 related skills 时读取。
- `references/gotchas-ledger.md`：需要把真实 mistake / correction / rework / verification failure 转成 lightweight regression memory 时读取。
- `templates/gotcha-entry-template.md`：需要输出 gotcha candidate 或 gotcha promotion proposal 时使用。
- `wuyong-knowledge-router`：需要判断落点时使用。
- `wuyong-knowledge-distiller`：需要把 correction candidate 提炼成 verified / assumptions / not-knowledge proposal 时使用。
- `wuyong-closeout-sync`：任何真实 memory 或 docs 写入前的收尾确认边界。

## 交付与验证

交付时必须包含：

- Correction Memory Status：recall_status、relevant_corrections、active_avoidance_checklist、capture_status、promotion_required。
- Self-Improving Preflight：memory_root、loaded、hot_memory、project_memory、domain_memory、recent_corrections、unresolved_errors、cold_loaded、must_obey。
- Postflight Learning Summary：本轮新增 corrections、errors、feature_requests、reflections 数量；unresolved errors；promotion_candidates。
- Skill Defect Assessment：is_skill_defect_candidate、related_skill、should_update_aiskill、selftest_update_needed、requires_user_confirmation。
- Aiskill Update Suggestion：related_skill、suggested_aiskill_changes、selftest_gap、suggested_commands、user_confirmation_needed。
- Correction Improvement Proposal：correction_candidate、related_skill、recurrence_risk、should_update_skill、proposed_target、aiskill_update_suggestion、user_confirmation_needed。
- Correction entry 或 promotion proposal 时必须使用模板字段。
- Gotcha entry 必须包含 gotcha_id、area、trigger、old_failure_pattern、avoidance_rule、evidence_required、source_task_no、source_run_id、recurrence_count、priority 和 status。
- 如果没有相关 correction，必须写 `none found`，不要编造。
- 如果验证失败，必须记录失败命令、失败原因、是否与本次改动相关，以及下一步建议。

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/macos/self-test.sh
python3 scripts/run_self_improving_selftest.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/audit_skill_cluster.py
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_all_checks.py
```

Windows 11 验证：

```powershell
powershell -ExecutionPolicy Bypass -File .\wuyong-correction-memory\scripts\windows\self-test.ps1
py -3 scripts\run_self_improving_selftest.py
py -3 scripts\wuyong_skill_versions.py verify
py -3 scripts\audit_skill_cluster.py
py -3 scripts\run_task_wizard_selftest.py
py -3 scripts\run_all_checks.py
```

Linux 验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/linux/self-test.sh
python3 scripts/run_self_improving_selftest.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/audit_skill_cluster.py
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_all_checks.py
```
