# wuyong-loop-task

`wuyong-loop-task` 是显式调用的 loop task facade。它把长期工程任务整理成 loop task contract、state seed、iteration plan、maker/checker verification 和 workflow-runtime handoff，不执行 runner、不启动 agents、不新增 task-wizard 菜单项。

最小验证：

```bash
bash wuyong-loop-task/scripts/self-test.sh
python3 scripts/sync_skill_capabilities.py --check --skill wuyong-loop-task
python3 scripts/validate_skill_capabilities.py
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
