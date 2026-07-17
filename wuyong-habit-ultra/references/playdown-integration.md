# Playdown Integration

`wuyong-habit-ultra` 只在 playdown Worker 当前 task 内部并行。它不改变 playdown Supervisor、one-shot Worker 或单写者协议。

## Invariants

- playdown Supervisor 不变。
- ultra 仅用于单个 Worker 当前 task 内部并行。
- Worker 仍只读取当前 `task.json`。
- Worker 仍只能修改 `task.json` allowed paths。
- Worker 必须写 heartbeat/progress/events/result.json。
- Worker 不允许写 `serial_state.json`。
- Worker 不允许写 `task_index.csv`。
- Worker 不允许写 `gates/`、`waves/`、`recovery/`、`state/`。
- Worker 写 result 后退出，不继续领取下一个任务。

## result.json

`result.json` 必须包含 `ultra_agent_summary`：

```json
{
  "ultra_agent_summary": {
    "agent_floor": 8,
    "baseline_target_agent_count": 8,
    "desired_target_agent_count": 8,
    "effective_target_agent_count": 8,
    "task_agent_ceiling": null,
    "mode_hard_ceiling": 8,
    "no_static_agent_ceiling": false,
    "static_agent_cap_enabled": false,
    "spawned_agent_count": 0,
    "current_active_agent_count": 0,
    "agent_spawn_status": "blocked|partial|satisfied",
    "target_attainment": "blocked|partial|reached",
    "scale_decision": "blocked|hold|scale_up|scale_down",
    "downshift_reason": "",
    "shard_count": 0,
    "shard_results": [],
    "integration_summary": "",
    "verification_summary": "",
    "evidence_manifest": []
  }
}
```

这里的 `mode_hard_ceiling: 8` 是同时运行安全上限，不是 fixed static pool。playdown Worker 仍必须自适应计算 `effective_target_agent_count`；不能因为 `static_agent_cap_enabled: false` 而忽略 safety ceiling，也不能因为 safety ceiling 为 8 就强行维持 8 个 agent。

缺少真实 `agent_evidence` 时，`agent_spawn_status` 不能写 `satisfied`。
