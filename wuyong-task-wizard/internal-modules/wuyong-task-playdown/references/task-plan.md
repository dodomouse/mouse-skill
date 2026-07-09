# TASK_PLAN.md Specification

`TASK_PLAN.md` 是 `wuyong-task-playdown` 在 `execution_allowed=false` 阶段读取的任务计划输入。

它不直接代表执行完成，也不能绕过 Supervisor 的 gate、blocker、wave diagnosis 和 final summary。

## 文件位置

默认目标位置：

```text
PLAN_ROOT/TASK_PLAN.md
```

其中 `PLAN_ROOT` 默认是：

```text
IMPLEMENTATION_ROOT/playdown
```

## 必需格式

`tool.py ingest-task-plan --task-plan <TASK_PLAN.md>` 会读取 Markdown 中的第一个 JSON 代码块。

推荐格式：

````md
# TASK_PLAN.md

```json
{
  "plan_name": "example",
  "execution_allowed": false,
  "tasks": [
    {
      "task_id": "T001",
      "title": "First executable slice",
      "owner": "workerA",
      "goal": "Describe the first worker-owned slice",
      "pass_criteria": "Describe the minimal PASS condition",
      "acceptance_criteria": [
        "State the acceptance rule"
      ],
      "verification": [
        "State the verification step"
      ]
    }
  ]
}
```
````

## 必需字段

顶层：

- `plan_name`
- `execution_allowed`
- `tasks`

每个任务：

- `task_id`
- `title`
- `owner`
- `goal`
- `pass_criteria`

## 推荐字段

每个任务可以补充：

- `depends_on`
- `blocks`
- `unlocks`
- `allowed_paths`
- `forbidden_paths`
- `acceptance_criteria`
- `verification`
- `evidence_requirements`
- `failure_policy`
- `worker_exit_policy`
- `task_kind`

## Owner 规则

- Worker 任务的 `owner` 写当前 `WORKER_ID`，默认 `workerA`。
- Supervisor 任务的 `owner` 写 `supervisor`。
- Worker 任务必须能按 `phase_1_prepare`、`phase_2_execute`、`phase_3_finalize` 执行。

## 执行规则

- 默认保持 `execution_allowed=false`。
- 人工确认前不要在 `TASK_PLAN.md` 中把执行开关改成 `true`。
- 导入计划后，仍需显式运行 `set-execution-allowed --allowed true` 才能 dispatch Worker。
- 不能把“所有任务都有 result.json”当作完成标准。
- 完成标准必须包含 gate、blocker、wave diagnosis 和 `state/final_summary.json`。
- 停止或宣称完成前必须声明并满足 Supervisor 五项停止闸门：`recoverable_by_autotest_code = 0`、`recoverable_by_product_probe = 0`、`rerun_needed = 0`、`pending_task_queue = 0`、context 已写入并按要求 push。

## Blocker 规则

如果预见 blocker，任务计划应写清：

- blocker category
- affected tasks
- recovery boundary
- final blocker 是否允许保留
- 需要用户决策时的最小问题

`final_blocked` 收口前必须经过 `final-blocker-audit`，不能直接写 final summary。
