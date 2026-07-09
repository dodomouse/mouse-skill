# Task ID Policy

- 用户看到的编号是 6 位数字，例如 `123456`。
- 内部 task_id 固定为 `task-123456`。
- run_id 使用 `run-YYYYMMDD-HHMMSS-jst`。
- 编号在 `TASK_CONTEXT_ROOT/registry/next-task-no.json` 中递增分配。
- 分配后永不复用；completed / archived 任务也可恢复查看。
- 恢复旧任务时创建新的 run_id，不复用旧 run_id。
- registry 损坏时不得静默覆盖，工具必须输出结构化错误。
