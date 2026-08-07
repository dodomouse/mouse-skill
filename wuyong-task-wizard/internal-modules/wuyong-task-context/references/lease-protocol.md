# Lease Protocol

Lease 只属于 admitted Managed Workflow 的 canonical namespace；它与 project-local snapshot、
workflow id 和 run id 绑定，不是独立 task queue 或用户可选生命周期。

```json
{
  "task_id": "task-alpha",
  "workflow_id": "workflow-alpha",
  "run_id": "run-20260504-153012-jst",
  "holder_identity": "runtime-agent-or-host-id",
  "status": "active",
  "started_at": "2026-05-04T15:30:12+09:00",
  "updated_at": "2026-05-04T15:30:12+09:00",
  "implementation_root": "/absolute/project/root",
  "snapshot_revision": 2
}
```

## Active Lease

active lease 存在时，第二个 writer 必须 fail closed。只有绑定相同 project/task/workflow 的
宿主授权 takeover/reconciliation 才能替换 holder；模型输出或调用方自报状态不能放行。

## Stale Lease

stale 只能由确定性 process identity、超时和 canonical state 共同判定。无法判断时按
running-risk 处理并保持只读。lease 更新必须与 snapshot CAS / workflow state reconciliation
同一受控写路径完成；本 Module 不提供 standalone acquire/release CLI。
