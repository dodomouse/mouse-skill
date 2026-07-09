# Recovery Loop

本文件定义 `wuyong-task-playdown 5.6` 的 wave、blocker 和 recovery loop 协议。

## 核心原则

- Supervisor 是唯一全局状态写入者。
- Worker 只执行一个任务，写 result、evidence、report 后退出。
- 不能用 `result.json` 数量判断完成。
- `task_execution_status` 属于任务。
- `gate_status` 属于 Supervisor 验收。
- `resolution_status` 属于 blocker。
- recovery task 必须分成 repair task 和 rerun task。
- `final_blocked` 收口前必须运行 `final-blocker-audit`。
- 审计失败时必须 `next_action=generate_recovery_wave`，不能直接 final_summary 收口。
- 停止或宣称完成前必须同时满足五项 Supervisor 停止条件。
- Developer Context Refresh 是可恢复会话中断，必须从最近 checkpoint 续跑。

## Wave 类型

- `wave_001_initial`：初始串行任务链。
- `wave_NNN_recovery`：只做修复，不重跑业务任务。
- `wave_NNN_rerun`：只重跑受 repair 影响的原始任务。

推荐目录：

```text
playdown/
  waves/
    wave_001_initial/
      tasks/
      results/
      diagnosis.json
      summary.json
    wave_002_recovery/
      tasks/
      results/
      diagnosis.json
      summary.json
    wave_003_rerun/
      tasks/
      results/
      diagnosis.json
      summary.json
  recovery/
    blockers.json
    recovery_index.csv
  state/
    final_summary.json
    decision_request.md
```

## Blocker Signature

signature 必须稳定，不能依赖每轮变化的 blocker_id。

格式：

```text
<category>:<normalized_target>:<normalized_reason>
```

示例：

```text
missing_input:T014:project_list_response
forbidden_path:example-private-client:write_denied
verification_failed:T018:expected_project_not_found
environment_missing:python_module:playwright
user_decision_required:forbidden_path_change:example-private-client
```

## Recovery Loop

Supervisor 的循环逻辑：

```text
diagnose current wave

while recoverable_blockers > 0 or partial_tasks > 0:
    classify blockers by signature
    if limits reached:
        run final-blocker-audit before any final_blocked closeout
        if audit.next_action == generate_recovery_wave:
            generate recovery task for audited blockers
            continue
        upgrade non-recoverable repeated blockers to final_blocked or needs_user_decision
        break

    generate repair wave
    execute repair tasks
    diagnose repair wave

    generate rerun wave for affected original tasks
    execute rerun tasks
    diagnose rerun wave

    update blockers.json and serial_state.json
```

## Developer Context Refresh 恢复

如果执行过程中出现新的 developer/system/environment context、permissions instructions、collaboration mode、filesystem sandbox、approval policy、environment_context 或 tool/connector 可用性说明刷新，Supervisor 必须将其分类为：

```json
{
  "interruption_kind": "recoverable_session_context_refresh",
  "user_stop": false,
  "should_resume": true,
  "should_reinitialize": false,
  "resume_from": "latest_checkpoint"
}
```

处理要求：

1. 不重新初始化 playdown，不清空 wave、result、evidence、state 或 context。
2. 不把当前任务标记为 failed 或 final_blocked。
3. 读取最近 checkpoint：已完成 wave summary、最新 evidence 目录、最新 state json、当前 git status。
4. 工具调用之间被刷新时，继续下一步。
5. wave 执行中被刷新时，先检查该 wave 的 summary/evidence：完整则进入下一 wave，部分则补齐当前 wave，缺失则重新执行当前 wave。
6. 只有用户明确输入 `stop`、写入 `STOP` 文件、或发送 `Ctrl+C/SIGINT`，才视为用户主动停止。

## Recovery Limits

默认策略：

```json
{
  "max_recovery_waves": 5,
  "max_attempts_per_blocker": 2,
  "same_blocker_signature_limit": 2
}
```

达到限制时：

- 如果自动修复无意义，标记 `final_blocked`
- 如果需要路径、权限、产品取舍或范围变更，标记 `needs_user_decision`
- 如果 blocker 原因命中 `final-blocker-audit` 的可恢复缺口规则，不能标记为可收口的 `final_blocked`，必须生成 recovery task
- 写入 wave summary 和 `recovery/blockers.json`

## Final Blocker Audit 硬规则

`final-blocker-audit` 是 `completed_with_final_blockers` 的强制审计步骤。只要准备把剩余 blocker 作为 `final_blocked` 收口，Supervisor 就必须先运行它。

审计输入至少包含：

1. 当前所有 `final_blocked` blocker
2. blocker 的 `signature`、`reason`、`normalized_reason`
3. 对应 task、gate、evidence 和 result 摘要
4. 当前 recovery 尝试次数和 wave 诊断

审计规则：

- 如果任一 blocker 的 `reason`、`normalized_reason` 或证据摘要包含 `missing runner`、`missing fixture`、`missing evidence`、`missing command`、`missing protocol wrapper`、`missing UI automation`、`missing task-level proof`，审计必须失败
- 审计失败时，输出必须包含 `next_action=generate_recovery_wave`
- `next_action=generate_recovery_wave` 时，Supervisor 必须生成下一轮 recovery task，并把这些 blocker 恢复为待修复缺口
- 禁止把 recoverable blocker 改名为 `final_blocked`、改 signature/category/reason、或清空 recoverable 计数后停止
- `completed_with_final_blockers` 只接受通过 `final-blocker-audit` 的 final blockers
- `final_summary.json` 必须记录 `final_blocker_audit_status=pass`

## Decision Request

只要出现 `needs_user_decision`，Supervisor 必须写：

```text
playdown/state/decision_request.md
```

内容必须包含：

1. 当前卡在哪里
2. 哪些 task 受影响
3. 为什么不能自动恢复
4. 用户可选方案
5. 推荐方案
6. 用户确认后如何继续

## 收口规则

`completed_success` 需要同时满足：

- 所有 required task 都 `gate_status=pass` 或合法 `skipped`
- 没有 `partial` task
- 没有 `recoverable` blocker
- 没有未诊断 blocker
- `state/final_summary.json` 已写入
- `recoverable_by_autotest_code = 0`
- `recoverable_by_product_probe = 0`
- `rerun_needed = 0`
- `pending_task_queue = 0`
- context 已写入并按要求 push

`completed_with_final_blockers` 允许存在 `final_blocked`，但必须：

- 没有 `recoverable` blocker
- 没有 `needs_user_decision`
- 已运行 `final-blocker-audit`，且审计结果为 pass
- 审计没有返回 `next_action=generate_recovery_wave`
- `rerun_needed = 0` 且 `pending_task_queue = 0`
- context 已写入并按要求 push
- final_summary 清楚列出 final blockers 和影响范围

`paused_needs_user_decision` 必须：

- 写 `state/decision_request.md`
- 保留 serial_state、wave diagnosis 和 blocker evidence
- 等用户决策后恢复
