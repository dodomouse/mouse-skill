# Lease Protocol

每个任务有一个 `lease.json`：

```json
{
  "global_task_no": "123456",
  "run_id": "run-20260504-153012-jst",
  "holder": "codex",
  "status": "active",
  "started_at": "2026-05-04T15:30:12+09:00",
  "updated_at": "2026-05-04T15:30:12+09:00",
  "implementation_root": ""
}
```

## Active Lease

active lease 存在时不得直接继续执行。必须输出编号选项：

1. 只读查看上下文
2. 我确认旧 Codex 已停止，接管任务
3. 生成接管报告
4. 停止

## Stale Lease

stale lease 也不能静默接管。必须说明 stale 判断依据，并让用户选择只读、确认接管、接管报告或停止。

无法判断时按 running-risk 处理，默认只读。
