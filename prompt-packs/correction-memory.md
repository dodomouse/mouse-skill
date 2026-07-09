# Correction Memory

## Purpose

内部 prompt pack，用于在 `wuyong-task-wizard` 中执行 correction recall、live capture、Avoidance Checklist 生成和 closeout promotion proposal。它不是公开入口，不要求用户选择 `wuyong-correction-memory`。

## Use When

- 用户指出 Codex 错误、误解、越权、漏读上下文、路径猜测、重复犯错、验证不足或错误执行策略。
- wizard 启动、任务规划、执行、验证或 closeout 前需要 recall correction memory。
- closeout 需要判断 correction candidate 应 discard、current-run context、project correction ledger、project `AGENTS.md` proposal、`KNOWLEDGE_ROOT` proposal 或 skill update proposal。

## Variables

- `PROJECT`
- `TASK_TYPE`
- `SKILL_ROUTE`
- `IMPLEMENTATION_ROOT`
- `CONTEXT_ROOT`
- `ARTIFACT_ROOT`
- `KNOWLEDGE_ROOT`
- `USER_CORRECTION`
- `CURRENT_TASK`
- `KNOWN_CORRECTIONS`
- `SELF_IMPROVING_MEMORY_ROOT`

## Prompt

使用以下内部能力，不要求用户记忆或选择这些名称：

- `wizard ???? `wuyong-correction-memory``
- `wizard ???? `wuyong-knowledge-router``
- `wizard ???? `wuyong-knowledge-distiller``
- `wizard ???? `wuyong-closeout-sync``

项目与任务：

```text
PROJECT={{PROJECT}}
TASK_TYPE={{TASK_TYPE}}
SKILL_ROUTE={{SKILL_ROUTE}}
CURRENT_TASK={{CURRENT_TASK}}
```

路径契约：

```text
IMPLEMENTATION_ROOT={{IMPLEMENTATION_ROOT}}
CONTEXT_ROOT={{CONTEXT_ROOT}}
ARTIFACT_ROOT={{ARTIFACT_ROOT}}
KNOWLEDGE_ROOT={{KNOWLEDGE_ROOT}}
```

用户纠错：

```text
{{USER_CORRECTION}}
```

已知 correction memory：

```text
{{KNOWN_CORRECTIONS}}
```

Self-improving memory root：

```text
{{SELF_IMPROVING_MEMORY_ROOT}}
```

执行要求：

1. 判断用户输入是否是真正 correction、rework、重复犯错或违反已确认规则；正常需求变更或一次性澄清不写长期 correction memory。
2. 生成 Correction Memory Status：recall_status、relevant_corrections、active_avoidance_checklist、capture_status、promotion_required。
3. 执行 Self-Improving Preflight：只加载 HOT `memory.md`、匹配 project/domain 的 WARM、最近 high priority corrections 和 unresolved errors；COLD `archive/` 默认不加载。
4. 如果没有相关 correction，写 `none found`，不得捏造。
5. 把有效 correction 转成 future_directive，并生成 Avoidance Checklist。
6. 安全或路径边界类 correction 必须立即应用到当前任务。
7. 对每条 correction 输出 Skill Defect Assessment：判断是否是 `wuyong-*` skill、prompt pack、routing matrix、capability metadata 或 deterministic selftest 本身缺陷。
8. 如果是 skill defect candidate，输出 Aiskill Update Suggestion：related_skill、suggested_aiskill_changes、selftest_update_needed、selftest_gap、suggested_commands、requires_user_confirmation；默认 proposal-only，不自动修改 `aiskill`。
9. 如果类似 correction 已存在，更新 recurrence_count / last_seen / priority，不重复创建；重复 `>= 2` 生成项目级候选，重复 `>= 3` 生成 HOT 候选。
10. 命令/工具失败记录到 `errors.md`，长期能力诉求记录到 `feature-requests.md`，任务结束反思记录到 `reflections.md`；所有内容必须先脱敏。
11. 默认不直接写 `KNOWLEDGE_ROOT`、项目 `AGENTS.md`、README、docs、`CONTEXT_ROOT` 或全局 `~/.codex/AGENTS.md`。
12. 需要真实写入任何 memory、docs 或 root 时，只生成 promotion proposal，并用中文编号选项等待用户确认。
