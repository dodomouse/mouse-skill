---
name: wuyong-loop-task
description: 显式调用的 Loop Task 设计与执行入口：把长期工程任务整理成发现、交付、验证、持久化、调度五步循环，并交由 workflow runtime / verifier / evidence gate 受控推进。
---

# wuyong-loop-task

`wuyong-loop-task` 固定一个显式 loop task facade：把长期工程任务整理成可发现、可交付、可验证、可持久化、可调度的 loop task contract 和 state seed，再交给 `wuyong-workflow-runtime` / `wuyong-runtime-foundation` 受控推进。它不是默认入口，不是 runner，不恢复 Supervisor / broker / bridge / tmux / browser control plane。

## 触发条件

只在用户显式调用时触发：

- `$wuyong-loop-task`
- `使用 $wuyong-loop-task`
- `使用 wuyong-loop-task`
- `把这个任务设计成 loop task`

不要因普通“大项目”“长任务”“自动循环”“写代码直到完成”自动触发。普通任务仍由 `wuyong-task-wizard` Instruction Analysis 处理。

## 不触发条件

- 普通问答、普通单次 bugfix、小改动或 plan-only 请求。
- 用户没有明确 loop goal、状态文件策略、evaluator、budget 或人工复核点。
- 用户只是要求执行一次 `wuyong-workflow-runtime`。
- 用户要求自动后台、worktree、commit、push、PR、browser UI、HTTP server、tmux worker pool 或旧 Supervisor 控制面。

## 必填输入

- `loop goal`：长期目标和当前 loop 的可验收目标。
- `implementation root` 和 `project slug`。
- `discovery source`：问题、测试、issue、artifact、代码区域或外部来源摘要。
- `state file policy`：`CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`，`ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact`，raw evidence 只能进 artifact root。
- `evaluator` / `verifier`：独立于 generator，不能由同一个 generator 自评 done。
- `budget`：最大轮数、每轮 worker 数、最大改动文件数和 token budget policy。
- `human checkpoint`：每轮之间是否需要人工复核；默认需要。

## 标准流程

1. Intake：确认显式调用、目标、边界、预算、evaluator、state policy 和人工复核点。
2. Source / no-vendor adoption：外部资料只做 source card、claim map、adoption matrix，不复制全文、不 vendor prompt / hook / wrapper。
3. Loop Contract：生成 `loop-task-contract.json`，包含 discovery、handoff、verification、persistence、scheduling 和 workflow-runtime integration 字段。
4. State Seed：生成 `loop_state.json` / `loop_state.md`；Markdown 只写摘要和 artifact links。
5. Iteration Planning：生成下一轮 `iteration-plan.md` 和 worker result path，不执行 worker。
6. Handoff Packet：只列 work units、prompt template、expected result path 和 host-mediated ingest path。
7. Maker / Checker Verification：generator result 只能是 evidence input；independent evaluator / verifier 和 Verification Gate 才能支持 done。
8. Persistence：更新 iteration ledger、artifact links、evidence gaps 和 next action。
9. Next Action：只输出 `next_action` / `manual_next_run`；第一版不自动后台调度。

## Workflow Runtime 衔接

需要执行时，使用 `wuyong-workflow-runtime` 编译 `loop-until-done-skeleton`，然后由 workflow orchestrator 处理 `initialize-loop`、`plan-next-iteration`、`export-loop-delegation`、`ingest-loop-result`、`evaluate-loop-iteration`、`loop-status`、`next-action` 和 `synthesize-loop`。

`wuyong-loop-task` 只生成 facade contract、状态种子、模板和最小 validator；不复制 workflow-runtime runner / orchestrator 逻辑，不启动 agents，不创建 worktree。

## 状态判定

- `done`：只能在 Verification Gate 证据存在、maker/checker 分离满足、无 unresolved conflict 时由上层 gate 判定。
- `partial`：已有产物但缺少完整验证、复核或后续轮次。
- `blocked`：缺少必要输入、路径边界、evaluator、budget、state policy、人工决策或外部 capability。
- `unverified`：有 worker result 或计划，但没有独立 evaluator / verifier / Verification Gate evidence。
- `max_iterations`：达到预算轮数仍未满足 stop / done 条件。
- `needs_human_decision`：下一轮、stop condition、预算扩展、写入范围或调度方式需要人确认。

## 反合理化规则

| 常见跳步理由 | 必须遵守的现实约束 |
| --- | --- |
| “测试过了所以 done” | 必须有可审查 evidence link 和 Verification Gate；否则只能是 `unverified` 或 `partial`。 |
| “自己检查过了” | generator 自评不能替代 independent evaluator / verifier。 |
| “先自动跑起来” | 自动执行必须先有 contract、budget、state policy、human checkpoint 和授权；本 skill 第一版只输出 manual next action。 |
| “route packet 已经生成” | route packet、resume packet、checkpoint summary 都不是 Verification Gate。 |

## 红旗

- no evaluator / verifier。
- no state file。
- no budget。
- no human checkpoint。
- `automatic_execution=true`。
- `host_mediated_only=false`。
- generator 自评 `completion_decision=done`。
- raw evidence 写入 Markdown context。
- 请求恢复 Supervisor / broker / bridge / tmux worker pool / browser control plane。
- 请求自动 commit / push / PR。

## 按需读取

- `references/loop-engineering-principles.md`：需要解释五动作和六零件时读取。
- `references/loop-task-contract.md`：需要生成或审查 loop task contract 字段时读取。
- `references/maker-checker-verification.md`：需要判断 worker result、evaluator、verifier 和 done 证据时读取。
- `references/scheduling-budget-and-stop-rules.md`：需要设置 max iterations、human checkpoint、manual next run 和 stop rules 时读取。
- `references/workflow-runtime-integration.md`：需要对接 `wuyong-workflow-runtime` loop skeleton 时读取。
- `templates/`：需要生成 contract、state、iteration plan、worker/evaluator result 或 closeout 草案时读取。
- `scripts/loop_task.py`：需要 deterministic validation、state seed、plan-next 或 result evaluation 时运行。

## 验证证据

最低验证：

```bash
bash wuyong-loop-task/scripts/self-test.sh
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skills.py
python3 scripts/validate_skill_capabilities.py
python3 scripts/sync_skill_capabilities.py --check --skill wuyong-loop-task
python3 scripts/build_skill_capability_registry.py --check
```

可作为 evidence 的只有命令结果、validator JSON、diff、artifact links、independent evaluator / verifier result 和 Verification Gate 结果。计划、未执行 checklist、同会话 role-play reviewer、worker 自评和未核验 worker summary 都不能作为完成证据。

## 禁止行为

- 不新增 task-wizard 菜单项。
- 不把 `wuyong-loop-task` 写成默认公开入口。
- 不让普通任务自动触发。
- 不恢复 Supervisor / broker / bridge / worktree scheduler / tmux worker pool / browser UI / HTTP server。
- 不新增 shell/git/tmux/browser/commit/push/PR 控制入口。
- 不调用真实 Codex 自动写代码。
- 不自动创建 worktree。
- 不自动 commit、push 或 force push。
- 不把 raw logs、raw worker result、raw evidence 或大 JSON 写入 Markdown-only context。
- 不复制外部 PDF / 网页 / 第三方 skill 长段正文。
