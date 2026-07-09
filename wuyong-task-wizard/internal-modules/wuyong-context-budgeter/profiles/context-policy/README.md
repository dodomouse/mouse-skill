# Context Policy Profiles

这些 profile 供 `wuyong-task-wizard/internal-modules/wuyong-context-budgeter/scripts/context_load_plan.py` 读取，用于决定 shared-memory 的 HOT / WARM / COLD 加载策略。

它们不是用户入口，也不需要用户记忆；`wuyong-task-wizard` 在 resume、preflight 或 playdown 阶段按任务类型内部选择。

每个 profile 至少包含：

- `profile_name`
- `compressible_types`
- `forbidden_types`
- `hot_context_rules`
- `warm_context_rules`
- `recall_policy`
- `max_summary_length`
- `evidence_required`
- `compression_gate_required`

策略原则：

- 低风险日志、构建成功输出、测试通过输出、文件列表和重复搜索结果可以压缩。
- `diff_patch`、接口定义、协议字段、数据库字段、配置、业务规则、测试断言、安全策略和审查证据禁止普通摘要替代。
- project-specific 业务链路默认要求原文召回。
- 虚构 / 小说写作不再由本仓库内部 profile 承接；相关请求必须由 task-wizard route 标记为外部 Fiction Engine 或 blocked / needs_user_decision。
