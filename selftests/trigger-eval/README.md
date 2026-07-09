# Trigger Eval Selftest

`scripts/run_trigger_eval_selftest.py` 从每个登记 skill 的 `skill.capability.json` 读取 `validation.trigger_eval_cases`。

它只做 deterministic 覆盖检查：

- 每个 skill 至少有 1 个 `should_trigger` 和 1 个 `should_not_trigger`。
- `wuyong-task-wizard` 和 `wuyong-skill-auditor` 至少各有 3 个正例和 3 个反例。
- 反例不能把内部 skill 暴露成公开入口。
- 自然语言入口应优先路由到 `wuyong-task-wizard`。
