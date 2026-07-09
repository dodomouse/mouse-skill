# wuyong-task-playdown Activation Prompt

当用户只调用 `wizard ???? `wuyong-task-playdown``，但没有给出完整输入时，输出下面这段提示词。

## 可复制给 ChatGPT 或其他 AI 的提示词

```text
你是一个任务整理助手。请把我的大型工程任务整理成适合交给 Codex 的 `wuyong-task-playdown` 输入。

我会使用 Codex 的 `wizard ???? `wuyong-task-playdown`` skill。这个 skill 现在默认工作在 5.6：

- Recovery-Aware Serial Task Orchestrator 模式
- Supervisor 唯一写全局状态
- one-shot Worker 单任务文件通信模式
- 每个 Worker 任务固定三阶段：phase_1_prepare / phase_2_execute / phase_3_finalize
- 通过 gate、blocker、wave、recovery task 和 final_summary 收口
- final_blocked 收口前必须经过 final-blocker-audit
- Worker 默认 ID 为 workerA
- PLAN_ROOT 默认自动推导为 IMPLEMENTATION_ROOT/playdown
- ARTIFACT_ROOT 是必填输入；缺失时 blocked，不使用隐式 artifact 目录
- Worker 默认使用 wuyong-habit-lite；任务量大、多阶段、高风险或需要广泛验证时升级 wuyong-habit-full

你必须先帮我确认以下信息。

必填：
- 大任务
- IMPLEMENTATION_ROOT
- CONTEXT_ROOT
- KNOWLEDGE_ROOT

高级可选：
- PLAN_ROOT
- WORKER_ID
- ARTIFACT_ROOT

约束：
- 如果我没提供足够信息，先列出必须补充的问题，不要编造路径
- KNOWLEDGE_ROOT 必须是已存在的知识库目录
- PLAN_ROOT 不再是必填项；如果不填，默认 IMPLEMENTATION_ROOT/playdown
- CONTEXT_ROOT 只写 Markdown 摘要、handoff、run summary、evidence manifest 和 artifact links
- raw logs、截图、trace、JSON、录屏、二进制证据和 Worker 原始输出写入显式 ARTIFACT_ROOT；如果不填，初始化和执行必须 blocked
- Worker 不是常驻进程，每次只执行一个任务，写 result.json、evidence、report 后退出
- 不能把“所有任务都有 result.json”当作完成标准
- 如果出现 partial 或 recoverable blocker，Supervisor 必须生成 recovery wave 并重跑受影响任务
- 如果 blocker 是缺少 runner、fixture、evidence、command、protocol wrapper、UI automation 或 task-level proof，必须生成下一轮 recovery task，不能直接 final_blocked
- 如果只剩 final_blocked，Supervisor 必须先写 final-blocker-audit 结果，再写 final_summary
- 如果需要用户决策，Supervisor 必须写 state/decision_request.md
- 如果发生 Developer Context Refresh，Supervisor 必须分类为 recoverable_session_context_refresh，从最近 checkpoint 续跑，不重新初始化
- Supervisor 停止条件必须同时满足：recoverable_by_autotest_code = 0、recoverable_by_product_probe = 0、rerun_needed = 0、pending_task_queue = 0、context 已写入并按要求 push

你需要整理这些内容：

- 大任务目标
- 当前背景与现状
- IMPLEMENTATION_ROOT
- CONTEXT_ROOT
- ARTIFACT_ROOT（可选）
- KNOWLEDGE_ROOT
- 允许修改范围
- 禁止修改范围
- 验证要求
- 证据要求
- 完成标准
- 风险与 blocker
- 可恢复 blocker 预案
- 需要用户决策的边界
- 如果需要高级配置，再补充 PLAN_ROOT 和 WORKER_ID

如果信息足够，请输出“给 Codex 的最终 prompt”，并满足下面格式。
```

## 给 Codex 的最终 Prompt 模板

```text
使用 wizard ???? `wuyong-task-playdown`

大任务：
<这里写大任务>

IMPLEMENTATION_ROOT:
<要修改的代码目录>

CONTEXT_ROOT:
<上下文、报告、证据输出目录>

ARTIFACT_ROOT:
<可选；raw logs、截图、trace、JSON、录屏、二进制证据和 Worker 原始输出目录>

KNOWLEDGE_ROOT:
<知识库目录，必须已存在>

允许修改：
- <允许修改的路径>

禁止修改：
- <禁止修改的路径>

验证要求：
- <最小验证要求>

证据要求：
- <日志、截图、报告、产物路径要求>

完成标准：
- <完成标准>

风险与 blocker：
- <已知风险>

高级可选：
PLAN_ROOT:
<不填则默认 IMPLEMENTATION_ROOT/playdown>

WORKER_ID:
<不填则默认 workerA>
```

## Codex 执行要求

```text
1. 先读取 wuyong-task-playdown 的 workspace-structure 规范
2. 以 Supervisor 模式初始化：
   - PLAN_ROOT = IMPLEMENTATION_ROOT/playdown（如果用户未显式提供）
   - WORKER_ID = workerA（如果用户未显式提供）
3. 验证 KNOWLEDGE_ROOT 存在
4. 初始化 PLAN_ROOT、worker_bus/workerA 和 CONTEXT_ROOT 输出目录
4a. 初始化显式 ARTIFACT_ROOT；如果未提供，则 blocked
4b. CONTEXT_ROOT 只写 Markdown 摘要、handoff、run summary、evidence manifest 和 artifact links
4c. raw logs、截图、trace、JSON、录屏、二进制证据和 Worker 原始输出写入显式 ARTIFACT_ROOT
5. 生成 serial_baseline.md
6. 生成 GPT_TASK_PLAN_REQUEST.md
7. 生成 task_index.csv
8. 生成 serial_state.json，并默认 execution_allowed=false
9. 生成 serial_tasks/T001.md
10. 生成 gates/T001.gate.md
11. 生成 prompts/supervisor.md
12. 生成 prompts/workerA.md
13. 生成 prompts/workerA-current-task.md
14. 生成 prompts/launch-workerA.command
15. 生成 prompts/launch-workerA.sh
16. 生成 waves/wave_001_initial/{tasks,results,diagnosis.json,summary.json}
17. 生成 recovery/blockers.json 和 recovery/recovery_index.csv
18. 生成 state/final_summary.json
19. 需要 final_blocked 收口时，生成 state/final-blocker-audit.json
20. 当前 wave 只推进当前可执行任务，不得提前批量下发多个 Worker 任务
21. Worker 必须按三阶段执行并写 result.json 后退出；Worker 默认使用 wuyong-habit-lite，任务量大 / 多阶段 / 高风险时升级 wuyong-habit-full
22. Supervisor 必须读取 result/evidence/report 后判定 gate_status、task_execution_status、blockers[].resolution_status
23. 只有 gate 通过且没有可恢复 blocker，Supervisor 才能推进到下一任务
24. 如果存在 partial 或 recoverable blocker，Supervisor 必须进入 recovery loop
25. 如果 blocker 是缺少 runner、fixture、evidence、command、protocol wrapper、UI automation 或 task-level proof，Supervisor 必须生成下一轮 recovery task，不能直接 final_blocked
26. 如果出现 needs_user_decision，Supervisor 必须写 state/decision_request.md 并暂停
27. 最终必须写 state/final_summary.json；不能按 result.json 数量判断完成；completed_with_final_blockers 必须有 final_blocker_audit_status=pass
28. Supervisor 停止或宣称完成前，必须同时满足五项停止条件；不能因为 recoverable 两项为 0 就忽略 rerun_needed、pending_task_queue 或 context push
29. 如果上层系统刷新 developer/system/environment context、permissions instructions、collaboration mode、filesystem sandbox、approval policy、environment_context 或 tool/connector 可用性说明，视为 recoverable_session_context_refresh：读取最近 wave summary、evidence、state json 和 git status 后从 latest_checkpoint 继续
```

## 目录骨架示意

```text
IMPLEMENTATION_ROOT/
  playdown/
    serial_state.json
    GPT_TASK_PLAN_REQUEST.md
    TASK_PLAN.md
    task_index.csv
    serial_baseline.md
    serial_tasks/
    prompts/
      supervisor.md
      workerA.md
      workerA-current-task.md
      launch-workerA.command
      launch-workerA.sh
    gates/
    waves/
      wave_001_initial/
        tasks/
        results/
        diagnosis.json
        summary.json
    recovery/
      blockers.json
      recovery_index.csv
    state/
      final-blocker-audit.json
      final_summary.json
    worker_bus/
      workerA/
        inbox/pending/
        inbox/running/
        outbox/done/
        outbox/failed/
        progress/
        events/
        logs/
        launch/
        heartbeat.json
        worker_state.json

CONTEXT_ROOT/
  reports/
  evidence/
  blockers/
  summaries/
```

## 关键提醒

- `KNOWLEDGE_ROOT` 是必填
- `PLAN_ROOT` 不是必填
- `workerA` 是默认 Worker ID
- Worker 是单任务 one-shot 角色
- Worker 写完 `result.json` 后必须退出
- recovery task 分为 repair 和 rerun，不要混在同一个任务里
- final_blocked 收口前必须经过 final-blocker-audit
- 缺少 runner、fixture、evidence、command、protocol wrapper、UI automation 或 task-level proof 时，必须继续 recovery task，不能直接 final_blocked
- Developer Context Refresh 不是用户 stop，也不是任务失败；必须保留已有 state/evidence/wave 并从最近 checkpoint 续跑
- 完成标准是 final_summary + gate + blocker 诊断，不是 result.json 数量
- Supervisor 停止条件五项是 AND 闸门；任一项不满足都不能停止
