# Wizard Agent 持续补位优化：任务进度

更新时间：2026-07-17（Asia/Shanghai）

状态：开发中，`partial / unverified`。尚未通过最新 diff 的完整 Verification Gate。

## 目标与授权

- 目标：优化 `$wuyong-task-wizard $wuyong-habit-ultra` 的并发调度，使任一 agent 释放 slot 后立即补入新的 ready work unit，不等待整批或整个 wave。
- 用户已明确授权当前仓库内的代码、文档、测试和本地验证修改。
- 未授权 commit、push、PR 或 publish；禁止 force push。
- Ultra declared target 为 8；当前宿主总并发容量为 4（主 agent + 3 个子 agent），所以本轮 effective target 为 4。低于 8 的原因是 host capacity，不伪造 agent evidence。

## 已完成的实现

1. `scripts/habit_concurrency.py` 已加入事件驱动 slot refill：以 active + ready 池宽计算补位，终态后优先 `followup_task`，不可复用时再 `spawn_agent`。
2. `scripts/habit_gate.py`、canonical habit、Ultra modifier 与 runtime foundation 已区分唯一 `assignment_id` 和真实 `runtime_agent_id` / `spawn_call_id`；同一真实线程允许串行复用，但禁止两个同时 inflight assignment。
3. workflow runtime 已拆分 ready、inflight、stale、awaiting-result；`completed|failed|closed|cancelled|cleaned` 释放 slot，`stale` 继续占槽，必须显式 cleanup 或 `reattached`。
4. `stale -> reattached -> inflight` 已实现为不释放 slot 的恢复转换，并校验必须是原 assignment、原真实线程。
5. worker result intake 已要求 assignment/work-unit/真实 agent identity 强绑定；拒绝缺失字段、错误 work unit、错误真实线程及不接受结果的 assignment 状态。
6. workflow state assignment event 与 result intake 已加入项目本地 update lock，状态写入使用临时文件 + `os.replace`，避免并发 load/mutate/save 覆盖。
7. `workflowd.py` 已改为消费 delegation packet 中的 assignment-bound prompt；自动 driver 返回结果后先记录 `dispatched --dispatch-method auto-driver`，成功后才进入 intake。
8. 已补充 stale 恢复、跨字段 identity 冲突、结果拒绝不改状态、并发 assignment sequence、workflowd 自动链路等回归测试；这些新增用例仍需完成最新一轮执行。
9. 版本草案已更新：task-wizard 2.32、Ultra 0.8、workflow-runtime 1.5、canonical habit 1.4、runtime foundation 0.2，并新增 `RELEASE_NOTES_V8.5.md`。

## 关键设计边界

- 不为“满载”制造无意义 work unit；ready independent work 真实存在时才补位。
- 当前 finding verifier 依赖所有 worker 结果后的跨 work-unit dedupe / conflict 信息，因此保留全局 worker barrier。未来若做增量 verifier，必须先物化带 revision 与 provenance 的 provisional verifier，并在最终全局 reconciliation 中复核；当前未宣称已实现。
- `assignment_id` 只证明一次派发唯一性，不能替代真实 agent thread evidence。
- `stale` 不释放 slot；cleanup 才释放，reattach 只恢复原线程的 inflight 状态。

## 当前未收口事项

1. 重新运行 `scripts/run_workflow_runtime_continuous_refill_selftest.py`，修复新增测试或实现中的剩余失败。
2. 完成独立 P1/P2 审查，重点核对 state lock 所有权、assignment terminal transition、workflowd packet export 失败语义和 identity 交集规则。
3. 同步 `wuyong-workflow-runtime/README.md`、根 README、AGENTS、V8.5 release notes 与 capability 字段：stale/reattached、四个状态输出字段、state update lock、result identity、workflowd assignment-bound 自动路径。
4. 重新同步所有 capability source hash，并重建 skill/internal-module registries。
5. 冻结工作树后执行专项测试、Windows workflow self-test、版本/registry 检查、protected quick 和 protected full。
6. 执行 Change Impact Review 与最终 Verification Gate；当前不能写为 done/pass。

## 已有验证摘要

- 最新代码的 `py_compile`：`workflow_orchestrator.py`、`workflowd.py`、`auto_agent_driver.py` 与持续补位 selftest 均已通过语法编译。
- `git diff --check`：对最新 workflow 三个核心文件执行时通过。
- 较早一版 protected quick：74 PASS / 2 SKIP / 0 FAIL；由于之后继续修改了 workflow lock、intake 和 workflowd，此结果不能覆盖当前 diff。
- 最新持续补位 selftest 的一次执行在更新断言前报告 2 个预期错误码差异；断言与新增用例已更新，但后续执行被会话中断，必须重跑。
- 完整 full：尚未针对当前 diff 执行，状态为 `unverified`。

## 并发与降档记录

- from_target：8
- to_target：4
- reason：宿主仅提供 4 个总并发槽。
- refill_attempted：是；主线程曾保持主 agent + 3 个真实子 agent。
- 最近一次 refill：3 个子 agent 因宿主响应流断开退出；已尝试立即重建，但在用户追加保存上下文指令时再次结束。
- evidence policy：只承认真实 `runtime_agent_id` / `spawn_call_id`，不把同会话角色扮演计为 agent。

## 恢复顺序

```powershell
py -3 -X utf8 scripts/run_workflow_runtime_continuous_refill_selftest.py
py -3 -X utf8 -m py_compile wuyong-workflow-runtime/scripts/workflow_orchestrator.py wuyong-workflow-runtime/scripts/workflowd.py wuyong-workflow-runtime/scripts/auto_agent_driver.py
py -3 -X utf8 scripts/validate_skill_capabilities.py --schema --sync
py -3 -X utf8 scripts/build_skill_capability_registry.py
py -3 -X utf8 scripts/build_internal_module_capability_registry.py
py -3 -X utf8 scripts/wuyong_skill_versions.py verify
py -3 -X utf8 scripts/run_all_checks_protected.py --mode quick
py -3 -X utf8 scripts/run_all_checks_protected.py --mode full --format json --summary-only
git diff --check
git status --short
```

恢复时先检查当前工作树，保留用户已有修改；不要 commit、push 或创建分支。
