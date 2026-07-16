# Routing Consistency Selftest

`scripts/run_routing_consistency_selftest.py` 读取 routing matrix、internal-skill-coverage 和 capability registry。

覆盖范围：

- routing matrix 中的 canonical skill name 必须存在于 registry。
- 普通 route 默认使用 native Codex Direct Execution，不要求 `wuyong-habit-lite`、Workflow Admission 或 runtime artifact。
- large/playdown 只有确需多阶段协调、持久化恢复或 bounded recovery 时进入 Managed Workflow；原始工程请求已授权 repo-scoped execution，不重复确认。
- closeout、agent-friendly scaffold 和 publish 不能成为公开菜单项；用户已明确 commit/push 时不得追加同义确认，force push 仍禁止。
- takeover 默认只读。
- root layout 检测必须要求 README / AGENTS 优先。
- wizard、prompt pack、routing matrix 和输出模板必须包含 Routing Decision Record。
