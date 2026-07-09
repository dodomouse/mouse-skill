# Workspace Structure

本文件定义 `wuyong-task-playdown 5.6` 在 `Recovery-Aware Serial Task Orchestrator` 模式下的目录协议。

## 根目录角色

- `IMPLEMENTATION_ROOT`：业务代码目录，也是默认 `PLAN_ROOT` 的父目录
- `CONTEXT_ROOT`：Markdown 摘要、handoff、run summary、evidence manifest 和 artifact links 输出目录
- `ARTIFACT_ROOT`：必填输入；raw logs、截图、trace、JSON、录屏、二进制证据和 Worker 原始输出目录
- `KNOWLEDGE_ROOT`：用户提供的已有知识库目录，必须存在，默认只读，仅作为输入知识来源
- `PLAN_ROOT`：内部状态目录，默认 `IMPLEMENTATION_ROOT/playdown`
- `waves/`：每轮 initial、recovery、rerun 的任务、结果、诊断和摘要快照
- `recovery/`：跨 wave 的 blocker 索引和 recovery 任务索引
- `state/`：最终收口文件和用户决策请求

## 默认目录结构

```text
IMPLEMENTATION_ROOT/
  playdown/
    serial_state.json
    task_index.csv
    TASK_PLAN.md
    GPT_TASK_PLAN_REQUEST.md
    serial_baseline.md
    serial_tasks/
      T001.md
      T002.md
    prompts/
      T001.md
      supervisor.md
      workerA.md
      workerA-current-task.md
      launch-workerA.command
      launch-workerA.sh
    gates/
      T001.gate.md
      T002.gate.md
    blockers/
    locks/
      serial.lock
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
        inbox/
          pending/
          running/
        outbox/
          done/
          failed/
        progress/
        events/
        logs/
        launch/
        heartbeat.json
        worker_state.json
    artifacts/                  # only fallback when ARTIFACT_ROOT is absent

ARTIFACT_ROOT/
  <task_id>/
    logs/
    screenshots/
    traces/
    result-json/
    raw-output/

CONTEXT_ROOT/
  <project>/tasks/<task_id>/
    00-task-card.md
    01-handoff.md
    02-run-summary.md
    evidence-manifest.md
    artifact-links.md
    knowledge-update-proposal.md
  reports/                      # compatibility markdown reports
  evidence/                     # compatibility markdown manifests only
  blockers/
  summaries/

KNOWLEDGE_ROOT/
  ...
```

## PLAN_ROOT

`PLAN_ROOT` 是 Supervisor 的控制区。

必须由 Supervisor 创建或确认：

- `serial_state.json`
- `GPT_TASK_PLAN_REQUEST.md`
- `TASK_PLAN.md`（可在 plan-only 阶段生成后再用 `ingest-task-plan` 导入）
- `task_index.csv`
- `serial_baseline.md`
- `serial_tasks/`
- `prompts/`
- `gates/`
- `blockers/`
- `locks/`
- `waves/wave_001_initial/tasks`
- `waves/wave_001_initial/results`
- `recovery/`
- `state/`
- `worker_bus/<worker_id>/`

### serial_baseline.md

至少记录：

- 大任务摘要
- `implementation_root`
- `context_root`
- `artifact_root`
- `artifact_root_source`
- `knowledge_root`
- `plan_root`
- `worker_id`
- `worker_mode`
- `KNOWLEDGE_ROOT` 入口说明

### serial_tasks/Txxx.md

每个任务文件都应包含一个 `Task Spec JSON` 代码块，声明：

- `task_id`
- `title`
- `status`
- `depends_on`
- `blocks`
- `unlocks`
- `owner`
- `knowledge_inputs`
- `allowed_paths`
- `forbidden_paths`
- `acceptance_criteria`
- `verification`
- `evidence_requirements`
- `failure_policy`
- `worker_exit_policy`
- `phase_protocol`

每个任务必须按三阶段执行：

- `phase_1_prepare`：验收依赖任务产物、检查输入、路径边界和环境
- `phase_2_execute`：只执行当前任务
- `phase_3_finalize`：运行验证、清理任务局部临时环境、写报告和 result

### prompts/

至少包含：

- `supervisor.md`
- `<WORKER_ID>.md`
- `<WORKER_ID>-current-task.md`
- `launch-<WORKER_ID>.command`
- `launch-<WORKER_ID>.sh`
- `T001.md` 等任务 prompt

### worker_bus/<WORKER_ID>/

这是 Worker 和 Supervisor 的唯一文件通信区域。

- `inbox/pending/`：Supervisor 下发任务
- `inbox/running/`：Worker 领取后的运行中任务
- `outbox/done/`：Worker 成功结果
- `outbox/failed/`：Worker 失败或环境阻塞结果
- `progress/`：Worker 周期性进度
- `events/`：关键动作事件流
- `logs/`：Worker 日志
- `launch/`：Supervisor 为当前任务生成的 launch 辅助物
- `heartbeat.json`
- `worker_state.json`

### waves/

`waves/` 保存每一轮执行快照。

- `wave_001_initial/`：初始任务链
- `wave_NNN_recovery/`：repair task，只做修复
- `wave_NNN_rerun/`：rerun task，只重跑受影响的原始任务

每个 wave 至少包含：

- `tasks/`
- `results/`
- `diagnosis.json`
- `summary.json`

### recovery/

`recovery/` 保存跨 wave 的 blocker 和恢复索引：

- `blockers.json`：按 blocker signature 聚合
- `recovery_index.csv`：记录 repair/rerun 任务与 blocker、affected_tasks 的关系

### state/

`state/` 保存收口状态：

- `final-blocker-audit.json`（存在 `final_blocked` 候选时，写 `final_summary.json` 前必须存在）
- `final_summary.json`
- `decision_request.md`（仅 `needs_user_decision` 时必须存在）

## ARTIFACT_ROOT

`ARTIFACT_ROOT` 是必填输入；缺失时初始化和执行必须 blocked。

- `ARTIFACT_ROOT/<task_id>/logs/`
- `ARTIFACT_ROOT/<task_id>/screenshots/`
- `ARTIFACT_ROOT/<task_id>/traces/`
- `ARTIFACT_ROOT/<task_id>/result-json/`
- `ARTIFACT_ROOT/<task_id>/raw-output/`

如果未提供 `ARTIFACT_ROOT`，初始化和执行必须 blocked。final summary 必须记录显式 artifact root。

## CONTEXT_ROOT

`CONTEXT_ROOT` 不再承载 `plan/`，也不保存 raw artifacts。它只负责沉淀 Markdown 摘要、handoff、run summary、evidence manifest 和 artifact links：

- `<project>/tasks/<task_id>/00-task-card.md`
- `<project>/tasks/<task_id>/01-handoff.md`
- `<project>/tasks/<task_id>/02-run-summary.md`
- `<project>/tasks/<task_id>/evidence-manifest.md`
- `<project>/tasks/<task_id>/artifact-links.md`
- `<project>/tasks/<task_id>/knowledge-update-proposal.md`
- `reports/<task_id>/`（兼容 Markdown 报告）
- `evidence/<task_id>/`（兼容 Markdown manifest，不放 raw evidence）
- `blockers/`
- `summaries/`

建议：

- 每个任务生成一个 Markdown 报告或任务目录
- 每个任务生成一个 evidence manifest
- raw logs、截图、trace、JSON、录屏、二进制证据和 Worker 原始输出必须进入显式 `ARTIFACT_ROOT`
- 任何结果都不要直接散落到 `CONTEXT_ROOT` 根目录
- 报告、证据、blocker、summary、日志、进度、事件、result、状态文件和 Worker 文件通信输出都不能写入 `KNOWLEDGE_ROOT`
- `KNOWLEDGE_ROOT` 不自动创建、不修改、不删除，也不作为任何输出根目录

## 初始化顺序

1. 验证 `IMPLEMENTATION_ROOT` 存在
2. 验证 `KNOWLEDGE_ROOT` 存在
3. 推导或确认 `PLAN_ROOT`
4. 创建 `PLAN_ROOT`
5. 创建 `PLAN_ROOT/serial_tasks`
6. 创建 `PLAN_ROOT/prompts`
7. 创建 `PLAN_ROOT/gates`
8. 创建 `PLAN_ROOT/blockers`
9. 创建 `PLAN_ROOT/locks`
10. 创建 `PLAN_ROOT/waves/wave_001_initial/{tasks,results}`
11. 创建 `PLAN_ROOT/recovery`
12. 创建 `PLAN_ROOT/state`
13. 创建 `PLAN_ROOT/worker_bus/<worker_id>/...`
14. 创建 `CONTEXT_ROOT/reports`
15. 创建 `CONTEXT_ROOT/evidence`
16. 创建 `CONTEXT_ROOT/blockers`
17. 创建 `CONTEXT_ROOT/summaries`
18. 创建显式 `ARTIFACT_ROOT`；缺失时 blocked
19. 写 `serial_baseline.md`
20. 写 `GPT_TASK_PLAN_REQUEST.md`
21. 写 `task_index.csv`
22. 写 `serial_state.json`，默认 `execution_allowed=false`
23. 写 `waves/wave_001_initial/diagnosis.json`
24. 写 `waves/wave_001_initial/summary.json`
25. 写 `recovery/blockers.json`
26. 写 `state/final_summary.json`
27. 在需要 final_blocked 收口时写 `state/final-blocker-audit.json`
28. 写 Supervisor / Worker prompt

命令示例：

```bash
python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py init \
  --state "$IMPLEMENTATION_ROOT/playdown/serial_state.json" \
  --plan-name "<计划名>" \
  --implementation-root "$IMPLEMENTATION_ROOT" \
  --context-root "$CONTEXT_ROOT" \
  --artifact-root "$ARTIFACT_ROOT" \
  --knowledge-root "$KNOWLEDGE_ROOT"
```

如果需要覆盖默认 `PLAN_ROOT` 或 `WORKER_ID`：

```bash
python3 ~/.codex/skills/wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py init \
  --state "$PLAN_ROOT/serial_state.json" \
  --plan-name "<计划名>" \
  --implementation-root "$IMPLEMENTATION_ROOT" \
  --context-root "$CONTEXT_ROOT" \
  --knowledge-root "$KNOWLEDGE_ROOT" \
  --plan-root "$PLAN_ROOT" \
  --worker-id workerA \
  --worker-mode one_shot_file_bus
```

## Dispatch 顺序

当当前任务准备好交给 Worker：

1. `assert-ready`
2. 如果当前还是 plan-only，先运行 `set-execution-allowed --allowed true`
3. `dispatch-worker-task --state <serial_state.json> --task-id <Txxx>`
4. Supervisor 把 `prompts/<WORKER_ID>-current-task.md` 交给新的 Worker 窗口
5. Worker 从 `inbox/pending` 领取任务
6. Worker 写结果并退出

## 恢复检查

Supervisor 恢复时必须检查：

1. `serial_state.json`
2. `inbox/running`
3. `heartbeat.json`
4. `outbox/done`
5. `outbox/failed`
6. `waves/*/diagnosis.json`
7. `recovery/blockers.json`
8. `state/final-blocker-audit.json`
9. `state/final_summary.json`

恢复约束：

- 有结果但没 PASS，先做 gate
- heartbeat stale 只记 stale/blocker，不推进任务
- Worker 无结果退出，记 `WORKER_LOST` 或 `WORKER_EXIT_WITHOUT_RESULT`
- 只要仍有 `recoverable` blocker 或 `partial` task，就进入 recovery loop
- 如果 blocker 是缺少 runner、fixture、evidence、command、protocol wrapper、UI automation 或 task-level proof，必须生成下一轮 recovery task，不能直接 final_blocked
- 任何 final_blocked 收口前必须完成 final-blocker-audit；审计未通过时不得写 completed_with_final_blockers
- 出现 `needs_user_decision` 必须写 `state/decision_request.md` 并暂停
- Developer Context Refresh 必须分类为 `recoverable_session_context_refresh`，读取最近 wave summary、evidence、state json 和 git status 后从 `latest_checkpoint` 续跑，不重新初始化
- 不能用 `result.json` 数量作为完成标准

## 完成标准

成功完成必须满足：

- 所有 required task 都 `gate_status=pass` 或合法 skipped
- 没有 `task_execution_status=partial`
- 没有 `resolution_status=recoverable` 的 blocker
- `recoverable_by_autotest_code = 0`
- `recoverable_by_product_probe = 0`
- `rerun_needed = 0`
- `pending_task_queue = 0`
- context 已写入并按要求 push
- 没有未诊断 blocker
- `state/final_summary.json` 声明 `playdown_status=completed_success`

如果只剩 `final_blocked`，必须先写 `state/final-blocker-audit.json` 并让 `final_summary.final_blocker_audit_status=pass`，才能收口为 `completed_with_final_blockers`。

## Git 噪音

如果 `PLAN_ROOT` 在 git 仓库根 `IMPLEMENTATION_ROOT` 下：

- 优先把 `/<relative-plan-root>/` 写到 `.git/info/exclude`
- 不默认改 `.gitignore`
- 不支持把 monorepo 子目录误判成仓库根
