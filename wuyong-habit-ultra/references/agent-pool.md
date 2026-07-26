# Real Delegation Evidence

本文件不维护角色目录或固定 Agent 队列。

每次真实委派记录：

```yaml
assignment_id:
runtime_agent_id_or_spawn_call_id:
work_unit_id:
owned_paths: []
dependencies: []
status:
result_reference:
```

一个 runtime thread 可串行处理多个 assignment，但同一时刻只能有一个 inflight assignment。角色名、persona、计划项或数量声明不能替代真实 runtime identity。

宿主无委派能力时默认 `single_agent_fallback`；仅 `real_parallel_required=true` 时阻断。
