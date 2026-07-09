# wuyong-task-playdown

`wuyong-task-playdown` 用于把大型工程任务拆成可恢复、可审计、可串行推进的任务链。

当前版本：`5.7`

默认模式：`Recovery-Aware Serial Task Orchestrator`

## 核心模型

本 skill 由 Supervisor 驱动，不要求用户先创建外部 Codex A、Worker B 或常驻 Worker。

1. 用户给出大任务、三类必填根目录和推荐 `ARTIFACT_ROOT`。
2. Supervisor 初始化 `IMPLEMENTATION_ROOT/playdown`。
3. Supervisor 生成 `GPT_TASK_PLAN_REQUEST.md`，默认 `execution_allowed=false`。
4. 用户或 GPT 提供 `TASK_PLAN.md`。
5. Supervisor 通过 `ingest-task-plan` 读取任务计划。
6. Supervisor 每次只下发一个当前可执行任务到 `worker_bus/<WORKER_ID>`。
7. one-shot Worker 默认使用 `wuyong-habit-lite` 执行三阶段任务并写 `result.json` 后退出；任务量大、多阶段、高风险或需要广泛验证时升级到 `wuyong-habit-full`。
8. Supervisor 根据 gate、evidence、blocker、wave diagnosis 判定后续动作。
9. 存在可恢复 blocker 或 partial 任务时进入 recovery wave。
10. Supervisor 五项停止闸门全部满足后，最终写入 `state/final_summary.json` 收口。

## 最小输入

- 大任务
- `IMPLEMENTATION_ROOT`
- `CONTEXT_ROOT`
- `KNOWLEDGE_ROOT`

高级可选：

- `PLAN_ROOT`，默认 `IMPLEMENTATION_ROOT/playdown`
- `ARTIFACT_ROOT`，推荐用于 raw logs、截图、trace、JSON、录屏、二进制证据和 Worker 原始输出
- `WORKER_ID`，默认 `workerA`
- `WORKER_MODE`，默认 `one_shot_file_bus`

## 关键约束

- `KNOWLEDGE_ROOT` 必须存在，默认只读。
- `PLAN_ROOT` 是内部状态目录，不再要求用户手写。
- Supervisor 是 `serial_state.json` 的唯一写入者。
- Worker 永远不能写 `serial_state.json`、`task_index.csv`、`gates/`、`serial_tasks/`、`waves/`、`recovery/`、`state/` 或 `locks/serial.lock`。
- Worker 每次只领取一个任务，完成后立即退出。
- Worker 默认必须使用 `wuyong-habit-lite`；任务量大、多阶段、高风险或需要广泛验证时升级到 `wuyong-habit-full`。
- `CONTEXT_ROOT` 只放 Markdown 摘要、handoff、run summary、evidence manifest 和 artifact links。
- `ARTIFACT_ROOT` 放 raw logs、截图、trace、JSON、录屏、二进制证据和 Worker 原始输出；缺失时 blocked。
- Worker 可写 compressed observation summary，但 raw terminal / test / worker output 仍必须进入显式 `ARTIFACT_ROOT`；Supervisor gate 不得只依据压缩摘要判 PASS。
- 如果提供 `TASK_CONTEXT_ROOT`，Supervisor 会初始化 `TASK_CONTEXT_ROOT/shared-memory/`，并在 dispatch Worker task 时把 Context Intelligence 启动包写入 task JSON 和当前 Worker prompt。
- Worker 启动前默认读取 `shared-memory/hot.md` 和已知 `dedupe_key`；执行中把事实写入 `agent-findings.jsonl`，需要原文时写 `recall-requests.jsonl`。
- diff、接口、协议、数据库、配置、业务规则、测试断言、安全策略、审查证据、错误堆栈、project-specific 业务链路只能索引和召回，不得用普通摘要替代。
- Worker `DONE` 不等于任务 `PASS`。
- 不能把“所有任务都有 result.json”当作完成标准。
- `final_blocked` 收口前必须运行 `final-blocker-audit`。
- Developer Context Refresh 属于 `recoverable_session_context_refresh`，必须从最近 checkpoint 续跑，不重新初始化。
- 停止或宣称完成前必须同时满足 Supervisor 五项停止闸门：`recoverable_by_autotest_code = 0`、`recoverable_by_product_probe = 0`、`rerun_needed = 0`、`pending_task_queue = 0`、context 已写入并按要求 push。

## 主要文档

- [SKILL.md](./SKILL.md)
- [references/schema.md](./references/schema.md)
- [references/workspace-structure.md](./references/workspace-structure.md)
- [references/task-plan.md](./references/task-plan.md)
- [references/dual-window-e2e.md](./references/dual-window-e2e.md)
- [references/recovery-loop.md](./references/recovery-loop.md)
- [references/activation-prompt.md](./references/activation-prompt.md)
- [references/supervisor-prompt.md](./references/supervisor-prompt.md)
- [references/worker-one-shot-prompt.md](./references/worker-one-shot-prompt.md)
- [references/worker-bus.md](./references/worker-bus.md)
- [references/context-compression-in-worker-results.md](./references/context-compression-in-worker-results.md)

## 最小命令

初始化：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py init \
  --state "$IMPLEMENTATION_ROOT/playdown/serial_state.json" \
  --plan-name "<计划名>" \
  --implementation-root "$IMPLEMENTATION_ROOT" \
  --context-root "$CONTEXT_ROOT" \
  --artifact-root "$ARTIFACT_ROOT" \
  --knowledge-root "$KNOWLEDGE_ROOT"
```

导入任务计划并允许执行：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py ingest-task-plan \
  --state "$IMPLEMENTATION_ROOT/playdown/serial_state.json" \
  --task-plan "<TASK_PLAN.md>"

python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py set-execution-allowed \
  --state "$IMPLEMENTATION_ROOT/playdown/serial_state.json" \
  --allowed true
```

下发 Worker 任务：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py dispatch-worker-task \
  --state "$IMPLEMENTATION_ROOT/playdown/serial_state.json" \
  --task-id T001
```

恢复与收口：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py diagnose-wave \
  --state "$IMPLEMENTATION_ROOT/playdown/serial_state.json"

python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py final-blocker-audit \
  --state "$IMPLEMENTATION_ROOT/playdown/serial_state.json"

python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py write-final-summary \
  --state "$IMPLEMENTATION_ROOT/playdown/serial_state.json" \
  --playdown-status completed_success \
  --summary "<summary>"
```

## E2E 自测

升级后的多轮串行执行、自动诊断恢复和 wave 审计系统可以用下面两条命令验证：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/run_selftests.py --case all
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/assert_selftests.py --case all
```

覆盖用例：

- `PD-E2E-001 recovery_wave`：T003 缺少 `workspace/config/build-profile.json` 触发 recoverable blocker，生成 `wave_002_recovery` 和 `R002-001`，再生成 `wave_003_rerun` 重跑 T003-T006，最终 `completed_success`。
- `PD-E2E-002 final_blocked`：生成 `forbidden_path:D:/example-private-workspace/private_project/example-private-client` 的 `final_blocked`，不生成 recovery task，最终 `completed_with_final_blockers`。
- `PD-E2E-003 needs_user_decision`：生成 `needs_user_decision` blocker，写 `state/decision_request.md`，最终 `paused_needs_user_decision`。
