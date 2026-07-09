# Routing Consistency Selftest

`scripts/run_routing_consistency_selftest.py` 读取 routing matrix、internal-skill-coverage 和 capability registry。

覆盖范围：

- routing matrix 中的 canonical skill name 必须存在于 registry。
- 每个新任务分支必须包含 `wuyong-habit-lite`。
- large/playdown 默认 plan-only，正式执行必须用户确认后升级。
- closeout、agent-friendly scaffold 和 publish 不能成为公开菜单项；publish 只能作为 explicit optional gate，并且 push 需要单独确认。
- takeover 默认只读。
- root layout 检测必须要求 README / AGENTS 优先。
- wizard、prompt pack、routing matrix 和输出模板必须包含 Routing Decision Record。
