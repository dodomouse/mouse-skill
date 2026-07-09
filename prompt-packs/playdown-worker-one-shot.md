# Playdown Worker One Shot

## Purpose

启动一个 one-shot Worker，只处理一个 task，写结果后停止。

## Use When

- Supervisor 已下发单个 task file。
- 需要 Worker 独立执行一个明确任务。
- 需要严格避免 Worker 改全局状态。

## Variables

- WORKER_ID
- TASK_FILE
- IMPLEMENTATION_ROOT
- CONTEXT_ROOT
- ARTIFACT_ROOT
- KNOWLEDGE_ROOT

## Prompt

使用 `$wuyong-habit-full`、`wizard ???? `wuyong-task-playdown``、`wizard ???? `wuyong-evidence-guardian``。

Worker：

- `WORKER_ID={{WORKER_ID}}`
- `TASK_FILE={{TASK_FILE}}`

路径：

- `IMPLEMENTATION_ROOT={{IMPLEMENTATION_ROOT}}`
- `CONTEXT_ROOT={{CONTEXT_ROOT}}`
- `ARTIFACT_ROOT={{ARTIFACT_ROOT}}`
- `KNOWLEDGE_ROOT={{KNOWLEDGE_ROOT}}`

硬规则：

- 只领取一个 task。
- 不领取下一个。
- 不写 `serial_state.json`。
- 不写 `task_index.csv`。
- raw evidence 写 `ARTIFACT_ROOT`。
- Markdown context 只写 manifest、summary、handoff。
- 完成后停止。
- 不执行 force push 或任何强推操作。

输出产物：

- `heartbeat.json`
- `progress/<task_id>.progress.json`
- `events/<task_id>.events.jsonl`
- `outbox/done/<task_id>.result.json` 或 `outbox/failed/<task_id>.result.json`
- Markdown summary、handoff、evidence manifest 和 artifact links

验证方式：

- 检查只处理了 `TASK_FILE` 指向的一个 task。
- 检查 Worker 没有写全局状态。
- 检查 result 区分 success、partial、blocked、unverified。
- 不要把 partial 写成 pass。
