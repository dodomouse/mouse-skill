<!-- BEGIN WUYONG TASK INIT MANAGED SECTION -->

## Wuyong Project Baseline

- 项目画像：`project.agent-profile.json`
- 代码地图：`.code-map/`（静态候选不等于已验证事实）
- 业务知识：`{{BUSINESS_MAP_ROOT}}/`（确定结论必须可追溯 source/claim）
- 统一术语：读取 `project.agent-profile.json#/knowledge/domainLanguage` 的 `role`、`authoritySource` 与引用；Business Map 投影服从 Business Map，用户维护的领域文档可作为权威输入，proposal 不得当作事实。
- 重要决策：只读取 `project.agent-profile.json#/knowledge/decisionRecords` 引用的既有记录。
- 投影新鲜度：`project.init-manifest.json#/freshness/inputs/profileProjection`；状态异常时重新核对当前来源并刷新项目画像。
- Decision Record 使用 `all` 规则：`durable_impact`、`real_alternatives_and_tradeoffs`、`future_rationale_value` 三项必须同时成立。
- Decision Record 必须包含非空 `Context`、`Decision`、`Consequences`；不创建空 `CONTEXT.md`、`ADR.md` 或 `docs/DECISIONS.md`。
- 范围建议：`project.scope-policy.yaml`
- 验证配置：`project.verification-profile.yaml`
- 命令目录：`project.command-catalog.yaml`
- 高风险路径：{{HIGH_RISK_PATHS}}
- 当前任务最终由实时 workspace Scope Audit 检查；Git worktree 与普通目录分别使用 Git/filesystem evidence，项目策略、代码地图和业务知识不扩大业务目标。
- 强限制：没有用户当前消息中的显式创建新分支命令，绝对不允许创建新分支；提交代码、隔离工作、并发协作、Worktree、PR 或发布流程都不能推导该授权，缺少 `branch-creation-authorized` 时直接阻断，不得询问或建议创建分支。
- 范围外问题只报告，不顺手处理；未运行匹配验证不得声称完成。

<!-- END WUYONG TASK INIT MANAGED SECTION -->
