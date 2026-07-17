# Wizard Agent 持续补位优化：任务进度

更新时间：2026-07-17（Asia/Shanghai）

状态：已完成并推送。Verification Gate、Change Impact Review、提交与 push 均已通过。

## 目标与授权

- 目标：优化 `$wuyong-task-wizard $wuyong-habit-ultra` 的并发调度，使任一 agent 释放 slot 后立即补入新的 ready work unit，不等待整批或整个 wave。
- 用户已明确授权当前仓库内的代码、文档、测试和本地验证修改。
- 用户已明确授权 commit、push，并明确要求将 `codex_context/` 一并提交和 push；不创建分支、不执行 PR/publish，禁止 force push。
- Ultra declared target 为 8；当前宿主总并发容量为 4（主 agent + 3 个子 agent），所以本轮 effective target 为 4。低于 8 的原因是 host capacity，不伪造 agent evidence。

## 已完成的实现

1. `scripts/habit_concurrency.py` 已加入事件驱动 slot refill：以 active + ready 池宽计算补位，终态后优先 `followup_task`，不可复用时再 `spawn_agent`。
2. `scripts/habit_gate.py`、canonical habit、Ultra modifier 与 runtime foundation 已区分唯一 `assignment_id` 和真实 `runtime_agent_id` / `spawn_call_id`；同一真实线程允许串行复用，但禁止两个同时 inflight assignment。
3. workflow runtime 已拆分 ready、inflight、stale、awaiting-result；`completed|failed|closed|cancelled|cleaned` 释放 slot，`stale` 继续占槽，必须显式 cleanup 或 `reattached`。
4. `stale -> reattached -> inflight` 已实现为不释放 slot 的恢复转换，并校验必须是原 assignment、原真实线程。
5. worker result intake 已要求 assignment/work-unit/真实 agent identity 强绑定；拒绝缺失字段、错误 work unit、错误真实线程及不接受结果的 assignment 状态。
6. workflow state assignment event 与 result intake 已加入项目本地 update lock，状态写入使用临时文件 + `os.replace`，避免并发 load/mutate/save 覆盖。
7. `workflowd.py` 已改为消费 delegation packet 中的 assignment-bound prompt；自动 driver 返回结果后先记录 `dispatched --dispatch-method auto-driver`，成功后才进入 intake。
8. 已补充 stale 恢复、跨字段 identity 冲突、结果拒绝不改状态、并发 assignment sequence、workflowd 自动链路等回归测试；专项与完整 workflow-runtime 自测已通过。
9. 版本草案已更新：task-wizard 2.32、Ultra 0.8、workflow-runtime 1.5、canonical habit 1.4、runtime foundation 0.2，并新增 `RELEASE_NOTES_V8.5.md`。

## 关键设计边界

- 不为“满载”制造无意义 work unit；ready independent work 真实存在时才补位。
- 当前 finding verifier 依赖所有 worker 结果后的跨 work-unit dedupe / conflict 信息，因此保留全局 worker barrier。未来若做增量 verifier，必须先物化带 revision 与 provenance 的 provisional verifier，并在最终全局 reconciliation 中复核；当前未宣称已实现。
- `assignment_id` 只证明一次派发唯一性，不能替代真实 agent thread evidence。
- `stale` 不释放 slot；cleanup 才释放，reattach 只恢复原线程的 inflight 状态。

## 当前未收口事项

- 无。代码、测试、文档及本任务 `codex_context/` 已提交并推送到 `main`。

## 已有验证摘要

- `python3 scripts/run_workflow_runtime_continuous_refill_selftest.py`：PASS，包含 symlink/hardlink lock boundary negative cases。
- `python3 scripts/run_workflow_runtime_selftest.py`：PASS。
- `python3 test/test_autonomous_dispatcher.py`：23 项，1 skipped，PASS。
- `WUYONG_SKIP_EXTERNAL_DEPENDENCIES=1 python3 -m unittest discover -s test -p 'test_behavior_suites.py'`：22 项，PASS。
- `python3 wuyong-optimize-test/scripts/optimize_test.py check ... --strict`：`cochange_present`，无 gaps，PASS。
- quick 全检：76 PASS / 0 FAIL / 0 SKIP / 0 partial、blocked、timeout、unverified。
- P1 修复后的 full 全检：161 PASS / 2 SKIP / 0 FAIL / 0 partial、blocked、timeout、unverified；163 项检查中仅 `chrome-access-selftest` 与 `install-scope-windows-selftest` 因当前 macOS 环境 SKIP。
- capability validate/sync/schema/registry、版本 verify、manifest source/generated、`bash -n`、`py_compile`、`git diff --check`：均 PASS；最新 capability source hash 为 `sha256:36178ab0a9a2d1dae84b9207f6ef4380f35b408bf814610e61ee8536be809df9`。
- Change Impact Review：已完成。变更限定在持续补位状态机、跨进程锁边界、packet/result 原子 intake、workflowd fail-closed、兼容性修复、回归测试、能力注册表、发布说明与本任务上下文；未发现超出用户授权范围的文件或 raw artifact。

## 并发与降档记录

- from_target：8
- to_target：4
- reason：宿主仅提供 4 个总并发槽。
- refill_attempted：是；主线程曾保持主 agent + 3 个真实子 agent。
- 最近一次 refill：3 个子 agent 因宿主响应流断开退出；已尝试立即重建，但在用户追加保存上下文指令时再次结束。
- evidence policy：只承认真实 `runtime_agent_id` / `spawn_call_id`，不把同会话角色扮演计为 agent。

## 本轮执行与审查记录

- ultra declared target：8；host capacity：4；effective target：4（主线程 + 3 个真实子代理），原因仅为宿主并发容量。
- assignment IDs：`rerun-20260717-quick-final-017`、`rerun-20260717-race-recheck-021`、`rerun-20260717-posix-selftest-020`、`rerun-20260717-capability-final-022`、`rerun-20260717-quick-postselftest-023`。
- 争用审查最初发现 lock symlink/hardlink path-boundary P1；已加入 `O_NOFOLLOW`、regular/owner/mode/inode/link-count 校验与 symlink/hardlink canary 负向回归。
- 首次提交：`eca77a5`（代码、测试、文档与 `codex_context/`），已成功 push 到 `origin/main`。
- 二次上下文收口提交已生成并 push；该提交仅更新最终 closeout 状态。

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

恢复时先检查当前工作树，保留用户已有修改；本任务已完成，后续若有新改动再按新的用户授权处理 commit/push。
