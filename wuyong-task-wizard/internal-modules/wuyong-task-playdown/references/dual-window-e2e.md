# Dual-Window E2E

本文件给出一次最小的双窗口闭环验证步骤。

## 目录准备

```bash
mkdir -p /tmp/playdown-e2e/implementation
mkdir -p /tmp/playdown-e2e/context
mkdir -p /tmp/playdown-e2e/knowledge
```

## Window 1: Supervisor Init

```bash
python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py init \
  --state /tmp/playdown-e2e/implementation/playdown/serial_state.json \
  --plan-name "dual-window-e2e" \
  --implementation-root /tmp/playdown-e2e/implementation \
  --context-root /tmp/playdown-e2e/context \
  --knowledge-root /tmp/playdown-e2e/knowledge
```

初始化后先确认：

- `PLAN_ROOT=/tmp/playdown-e2e/implementation/playdown`
- `serial_state.json` 中 `execution_allowed=false`
- 已生成 `GPT_TASK_PLAN_REQUEST.md`
- 已生成 `waves/wave_001_initial/`
- 已生成 `recovery/blockers.json`
- 已生成 `state/final_summary.json`

## Window 1: Ingest Minimal TASK_PLAN.md

把下面内容写到 `/tmp/playdown-e2e/implementation/playdown/TASK_PLAN.md`：

````md
# TASK_PLAN

```json
{
  "plan_name": "dual-window-e2e",
  "execution_allowed": false,
  "tasks": [
    {
      "task_id": "T001",
      "title": "Run one worker-owned validation slice",
      "owner": "workerA",
      "goal": "Dispatch one task to workerA and verify the file bus closes cleanly",
      "pass_criteria": "workerA writes result.json, progress, events, and exits",
      "acceptance_criteria": [
        "workerA prompt says single-task only",
        "workerA writes heartbeat/progress/events/result files"
      ],
      "verification": [
        "Inspect worker_bus/workerA",
        "Inspect prompts/workerA-current-task.md"
      ]
    }
  ]
}
```
````

然后运行 `ingest-task-plan`：

```bash
python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py ingest-task-plan \
  --state /tmp/playdown-e2e/implementation/playdown/serial_state.json \
  --task-plan /tmp/playdown-e2e/implementation/playdown/TASK_PLAN.md
```

## Window 1: Plan-Only

plan-only 的定义就是保持 `execution_allowed=false`。此时可以检查：

```bash
python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py show \
  --state /tmp/playdown-e2e/implementation/playdown/serial_state.json
```

只要 `execution_allowed` 还是 `false`，`dispatch-worker-task` 就必须失败。

## Window 1: Dispatch T001

确认计划无误后，先打开执行开关，再 dispatch：

```bash
python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py set-execution-allowed \
  --state /tmp/playdown-e2e/implementation/playdown/serial_state.json \
  --allowed true

python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py assert-ready \
  --state /tmp/playdown-e2e/implementation/playdown/serial_state.json \
  --task-id T001

python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py dispatch-worker-task \
  --state /tmp/playdown-e2e/implementation/playdown/serial_state.json \
  --task-id T001
```

dispatch 后应看到：

- `worker_bus/workerA/inbox/pending/T001.task.json`
- `prompts/workerA-current-task.md`
- `prompts/launch-workerA.command`
- `prompts/launch-workerA.sh`

## Window 2: Start workerA

在第二个终端进入 `IMPLEMENTATION_ROOT`，Worker 默认使用 `wuyong-habit-lite`，并按 `prompts/workerA-current-task.md` 执行。任务量大、多阶段、高风险或需要广泛验证时升级到 `wuyong-habit-full`。

Worker 至少要写：

- `worker_bus/workerA/heartbeat.json`
- `worker_bus/workerA/progress/T001.progress.json`
- `worker_bus/workerA/events/T001.events.jsonl`
- `worker_bus/workerA/logs/T001/*.log`
- `ARTIFACT_ROOT/T001/` 下的 raw logs、截图、trace、JSON、录屏、二进制证据和 Worker 原始输出
- `CONTEXT_ROOT` 下的 Markdown evidence manifest 和 artifact links
- 成功时 `worker_bus/workerA/outbox/done/T001.result.json`
- 失败或环境阻塞时 `worker_bus/workerA/outbox/failed/T001.result.json`

Worker 必须按三阶段执行并在写完结果文件后退出，不能轮询下一个任务：

1. `phase_1_prepare`
2. `phase_2_execute`
3. `phase_3_finalize`

`result.json` 必须包含 `phase_report`、`task_execution_status`、`verification_result`、`artifacts[]`、`evidence_manifest` 和 `blockers[]`。

## Window 1: Gate 验收

Supervisor 验收最短闭环：

1. 读取 `gates/T001.gate.md`
2. 读取 `worker_bus/workerA/outbox/*/T001.result.json`
3. 对照 `worker_bus/workerA/progress/`、`events/`、`logs/` 和 `CONTEXT_ROOT/evidence/T001`
4. 生成 `CONTEXT_ROOT/reports/T001/report.md`
5. gate 通过后执行：

```bash
python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py pass-task \
  --state /tmp/playdown-e2e/implementation/playdown/serial_state.json \
  --task-id T001 \
  --summary "workerA one-shot validation passed" \
  --report-path /tmp/playdown-e2e/context/reports/T001/report.md
```

如果 gate 不满足，则不要推进状态，必要时改为：

```bash
python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py fail-task \
  --state /tmp/playdown-e2e/implementation/playdown/serial_state.json \
  --task-id T001 \
  --summary "workerA validation failed gate" \
  --report-path /tmp/playdown-e2e/context/reports/T001/report.md \
  --failure-type VALIDATION_FAIL \
  --task-execution-status partial \
  --blockers-json '[{"blocker_id":"B001","signature":"verification_failed:T001:e2e_gate","category":"verification_failed","normalized_target":"T001","normalized_reason":"e2e_gate","resolution_status":"recoverable","severity":"high","affected_tasks":["T001"],"evidence":[]}]'
```

然后诊断当前 wave：

```bash
python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py diagnose-wave \
  --state /tmp/playdown-e2e/implementation/playdown/serial_state.json
```

如果仍有 `recoverable` blocker，Supervisor 生成 recovery wave：

```bash
python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py create-wave \
  --state /tmp/playdown-e2e/implementation/playdown/serial_state.json \
  --wave-type recovery
```

恢复完成后再单独生成 rerun wave，不要把 repair 和 rerun 混在一个任务里。

最终收口必须写 `state/final_summary.json`：

```bash
python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py write-final-summary \
  --state /tmp/playdown-e2e/implementation/playdown/serial_state.json \
  --playdown-status completed_success \
  --summary "dual-window e2e completed"
```
