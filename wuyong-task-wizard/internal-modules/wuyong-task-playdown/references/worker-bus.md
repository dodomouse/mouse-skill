# Worker Bus Protocol

默认：

```text
WORKER_ID = workerA
WORKER_MODE = one_shot_file_bus
WORKER_BUS = PLAN_ROOT/worker_bus/workerA
```

## 任务下发

Supervisor 写：

```text
PLAN_ROOT/worker_bus/<WORKER_ID>/inbox/pending/<task_id>.task.json
```

同时生成：

```text
PLAN_ROOT/prompts/<WORKER_ID>-current-task.md
PLAN_ROOT/prompts/launch-<WORKER_ID>.command
PLAN_ROOT/prompts/launch-<WORKER_ID>.sh
```

## 任务领取

Worker 启动后必须原子移动：

```text
from: PLAN_ROOT/worker_bus/<WORKER_ID>/inbox/pending/<task_id>.task.json
to:   PLAN_ROOT/worker_bus/<WORKER_ID>/inbox/running/<task_id>.task.json
```

## 执行中输出

Worker 持续写：

```text
PLAN_ROOT/worker_bus/<WORKER_ID>/heartbeat.json
PLAN_ROOT/worker_bus/<WORKER_ID>/progress/<task_id>.progress.json
PLAN_ROOT/worker_bus/<WORKER_ID>/events/<task_id>.events.jsonl
PLAN_ROOT/worker_bus/<WORKER_ID>/logs/<task_id>/*.log
```

## 结束输出

成功：

```text
PLAN_ROOT/worker_bus/<WORKER_ID>/outbox/done/<task_id>.result.json
```

失败或环境阻塞：

```text
PLAN_ROOT/worker_bus/<WORKER_ID>/outbox/failed/<task_id>.result.json
```

## 禁止写入

Worker 禁止写：

```text
PLAN_ROOT/serial_state.json
PLAN_ROOT/task_index.csv
PLAN_ROOT/gates/
PLAN_ROOT/serial_tasks/
PLAN_ROOT/locks/serial.lock
```

## Supervisor 判定

- Worker `DONE` 不等于 `PASS`
- 只有 Supervisor 可以根据 gate 和 evidence 判定 `gate_status`、`task_execution_status` 和 blocker `resolution_status`
- 只有 Supervisor 可以推进 `serial_state.json`

## 恢复规则

Supervisor 恢复时必须检查：

1. `inbox/running`
2. `heartbeat.json`
3. `outbox/done`
4. `outbox/failed`

如果发现：

- `DONE` 结果存在但状态未推进：先做 gate
- heartbeat stale：标记 stale/blocker
- Worker 退出但没有 result：标记 `WORKER_LOST` 或 `WORKER_EXIT_WITHOUT_RESULT`
