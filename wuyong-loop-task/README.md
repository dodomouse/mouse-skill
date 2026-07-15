# wuyong-loop-task

`wuyong-loop-task` 是显式调用的 legacy-compatible loop task facade。它把长期工程任务整理成 loop task contract、state seed、iteration plan、maker/checker verification 和 workflow-runtime handoff，不执行 runner、不启动 agents、不新增 task-wizard 菜单项。

普通 final-goal route 的 bounded recovery 合同属于 `wuyong-workflow-runtime` autonomous recovery v2：前台 host-mediated、最多 10 轮、带 no-progress/same-failure 熔断和 unknown-outcome reconciliation。当前 bundled producer 缺少受信 token/cost telemetry，行为写入还缺少受信 workspace diff provider，因此完整自动多轮执行为 `host_capability_required`。它不会自动激活本 modifier，也不改写本 modifier 的旧 reader/human checkpoint 合同；两条路径最终都只能由 Verification Gate 判定完成。Ralph Loop 当前只作 compatibility identity，不是 execution backend。

最小验证：

```bash
bash wuyong-loop-task/scripts/self-test.sh
python3 scripts/sync_skill_capabilities.py --check --skill wuyong-loop-task
python3 scripts/validate_skill_capabilities.py
python3 test/test_autonomous_loop_runtime.py
python3 test/test_autonomous_workflow_bridge.py
```

脚本入口：

```bash
python3 wuyong-loop-task/scripts/loop_task.py validate-contract --contract <contract.json> --format json
python3 wuyong-loop-task/scripts/loop_task.py init-state --contract <contract.json> --output <loop_state.json> --format json
python3 wuyong-loop-task/scripts/loop_task.py plan-next --contract <contract.json> --state <loop_state.json> --output-dir <dir> --format json
python3 wuyong-loop-task/scripts/loop_task.py validate-worker-result --contract <contract.json> --state <loop_state.json> --result <worker-result.json> --format json
python3 wuyong-loop-task/scripts/loop_task.py evaluate-iteration --contract <contract.json> --state <loop_state.json> --result <worker-result.json> --output <evaluation.json> --format json
python3 wuyong-loop-task/scripts/loop_task.py status --state <loop_state.json> --format json
```
