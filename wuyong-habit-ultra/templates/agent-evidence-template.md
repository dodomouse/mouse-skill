# Ultra Agent Evidence

```json
{
  "execution_mode": "single-agent|parallel-independent",
  "real_parallel_required": false,
  "host_delegation_status": "available|unavailable",
  "fallback": "not-needed|single_agent_fallback|blocked",
  "work_units": [
    {
      "work_unit_id": "",
      "owned_paths": [],
      "dependencies": [],
      "acceptance": [],
      "assignment_id": "",
      "runtime_agent_id_or_spawn_call_id": "",
      "status": "pending|running|done|partial|blocked|failed",
      "result_reference": ""
    }
  ]
}
```

只有 owned paths 不冲突、依赖已满足且不存在共享可变状态的 work unit 才能并行。没有真实 subagent 能力时使用 `single_agent_fallback`；只有用户把真实并行设为硬前提时才能标记为 `blocked`。

Markdown summary:

| work_unit_id | owned_paths | dependencies | assignment_id | runtime_agent_id_or_spawn_call_id | status | result_reference |
| --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |
