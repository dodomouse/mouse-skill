# Ultra Agent Evidence

```json
{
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
  "target_attainment": "blocked|partial|reached",
  "scale_decision": "blocked|hold|scale_up|scale_down",
  "agent_spawn_status": "blocked|partial|satisfied",
  "failed_or_missing_agents": [],
  "agent_evidence": [
    {
      "role": "",
      "assignment_id": "",
      "runtime_agent_id": "",
      "spawn_call_id": "",
      "work_unit_id": "",
      "scope_key": "",
      "parallel_group": "",
      "resource_class": "readonly|write_candidate|verification|review|integration|control",
      "candidate_id": "",
      "worktree_id": "",
      "dedupe_key": "",
      "status": "pending|running|done|partial|blocked|failed",
      "scope": "",
      "files_examined": [],
      "one_line_result": "",
      "evidence_links": [],
      "unknowns": [],
      "blockers": []
    }
  ]
}
```

`mode_hard_ceiling: 8` 是 Ultra 的同时运行安全上限；`static_agent_cap_enabled: false` 表示 agent pool 仍按 ready work、容量、冲突、风险与验证能力自适应计算，不是固定始终运行 8 个 agent 的 static pool。因为 Ultra 确实存在 mode safety ceiling，`no_static_agent_ceiling` 必须为 `false`。

Markdown summary:

| role | assignment_id | runtime_agent_id / spawn_call_id | work_unit_id | status | scope | scope_key | resource_class | one_line_result | evidence_links |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |  |  |  |
