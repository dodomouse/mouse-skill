---
name: wuyong-loop-task
description: 公开 bounded-loop modifier：经 task-wizard 归一化，生成有界 contract，由 workflow runtime 与 Verification Gate 推进。
---

# wuyong-loop-task

`wuyong-loop-task` 是公开可发现的显式 route modifier，不是独立任务入口，不创建独立 lifecycle，也不是 autonomous runner。唯一生命周期由 `wuyong-task-wizard` 管理。普通最终目标可由 workflow runtime 内部启用 v2 managed recovery，但这不会自动激活本 modifier。

## Canonical Call 与兼容归一化

推荐调用：

```text
$wuyong-task-wizard $wuyong-loop-task <task>
```

直接 `$wuyong-loop-task <task>` 只执行 direct compatibility normalization：

```yaml
normalized_call: $wuyong-task-wizard $wuyong-loop-task <task>
normalization_target: task-wizard+route_modifier=bounded-loop
public_entry: false
public_modifier: true
```

显式 modifier 缺少必要输入时仍先进入 wizard Instruction Analysis，再返回 `needs_user_decision|blocked`；不能悄悄退成普通任务。普通“大项目”“长任务”“自动循环”不会自动启用本公开 modifier；符合条件的普通 final-goal route 可独立获得 workflow runtime v2 recovery strategy。

## Admission 与输入

必须确认：

- loop goal、当前轮可验收目标、`IMPLEMENTATION_ROOT` 与 project slug；
- discovery source、allowed paths、no-touch 与 raw evidence policy；
- 独立 evaluator / verifier，generator 不得自评 done；
- max iterations、每轮 work-unit / agent / 文件预算与 stop conditions；
- state policy：`CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`，`ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact`；
- explicit facade human checkpoint；旧 contract 默认每轮之间需要人工确认。

缺 goal、state、evaluator、budget、边界或 human checkpoint 时，不得生成 executable loop。

## Bounded Loop Contract

Loop Contract 必须覆盖五个阶段与四个 handoff：

1. discovery：读取问题、测试、issue、代码或 artifact，形成有界 work units；
2. delivery：maker 只交付本轮候选结果；
3. verification：checker / verifier 独立检查；
4. persistence：保存 state、iteration ledger、evidence links 与 gaps；
5. scheduling：由预算和人工检查点决定下一轮。

```yaml
handoffs:
  check: independent evaluator input
  stop: advisory stop_signal + source evidence
  wait: planned wait policy only
  authority: Verification Gate
completion_authority: Verification Gate
```

`stop_signal` 只是建议，必须绑定 artifact/source evidence；普通 summary 不能满足 stop evidence。wait policy 只生成计划，不 sleep、不 poll、不启动 daemon。达到 max iterations 时返回 `max_iterations`，不能伪造 done。

## Workflow Runtime Handoff

本 modifier只生成 facade contract、state seed、iteration plan 与 validator；执行统一交给 `wuyong-workflow-runtime` 的 bounded-loop state machine，并且只消费 `wuyong-runtime-foundation` 的 runtime primitives only。它不复制 orchestrator、runner、spawn driver、cache 或 worktree scheduler。

worker result、cache hit、route packet、resume packet 与 checkpoint summary都只是 evidence input。maker/checker 分离、无 unresolved conflict 且 Verification Gate 有真实命令或等价证据时，才可判定完成。

### v2 Managed Recovery 边界

v2 由 `wuyong-workflow-runtime/scripts/autonomous_loop.py` 掌权，不改变本 skill 的 explicit reader：

- final goal + execution authorization 且 Slice/Path/Policy/Test Oracle/independent verifier 齐全时默认可连续推进；
- `max_iterations=10`、`no_progress_limit=2`、`same_failure_limit=3`；正常轮次不逐步询问，异常/熔断/扩权才进入 checkpoint；
- crash/timeout 先 reconciliation，非幂等未知副作用不能自动 replay；
- Git/publish、凭据、生产 mutation、安全/Policy/Path block 与用户业务判断不循环；
- Ralph Loop 仅为 compatibility provider，不是执行 backend；完成权限仍属于 Verification Gate。

## 状态与人工检查点

- `done`：只由 Verification Gate 支撑。
- `partial`：已有产物但验证或后续轮次不完整。
- `blocked`：边界、policy、evaluator、state、budget 或外部 capability 缺失。
- `unverified`：只有计划或 worker result。
- `max_iterations`：预算耗尽但 stop 条件未满足。
- `needs_human_decision`：下一轮、扩预算、扩写入、stop 或调度方式等待 human checkpoint。

任何继续、停止、扩预算、扩大 allowed writes 或 publish 的决定都必须经过相应 gate；不自动 commit、push、PR 或 publish。

## 路径与安全边界

raw log、trace、worker result 与大 JSON 只进 ARTIFACT_ROOT；Markdown context 只保存摘要、manifest 和 links。外部资料按 no-vendor source/claim 摘要治理，不复制第三方长正文、prompt、hook 或 wrapper。

禁止恢复 Supervisor、broker、bridge、tmux pool、browser UI、HTTP server；禁止无界 autonomous while loop、自动 worktree、自动后台 daemon 或 worker commit/push。允许的 v2 仅是前台、host-mediated、最多 10 轮且有熔断的状态机。当前 bundled producer 的完整自动多轮执行为 `host_capability_required`；状态机 admission 不得被描述成 production loop 已可用。

## 按需读取与验证

详细字段与算法只在需要时读取：

- `references/loop-task-contract.md`
- `references/maker-checker-verification.md`
- `references/scheduling-budget-and-stop-rules.md`
- `references/workflow-runtime-integration.md`
- `scripts/loop_task.py`

版本历史与架构叙事统一见 `../README.md` 与 `../WUYONG_SKILL_CLUSTER.md`。

```bash
bash wuyong-loop-task/scripts/self-test.sh
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 test/test_autonomous_loop_runtime.py
python3 test/test_autonomous_workflow_bridge.py
```
