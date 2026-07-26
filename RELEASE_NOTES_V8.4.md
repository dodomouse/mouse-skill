# Release Notes V8.4

> 历史说明：本文件仅保留 V8.4 的迁移摘要，已由 [RELEASE_NOTES_V9.0.md](./RELEASE_NOTES_V9.0.md) 取代。当前执行、测试、运行时、安装与验收合同以 V9.0 和活跃 `SKILL.md` 为准。

## Native Codex Default

V8.4 开始把 Task Wizard 的普通工程执行收回 Codex 原生能力，并保留 Wuyong 的风险、路径、测试证据、验收和发布边界。V9.0 已进一步收口为强模型基线和六职责 Wizard。

## Direct Execution

普通分析、healthcheck、单 bug、小功能、单模块、文档和测试修改默认直接执行，不要求 Workflow Admission、任务编号、持久化上下文、运行时产物、Closeout Sync Report 或 final output copy。

明确的工程请求授权当前仓库内相关读写与本地验证。只有业务结果不明确、目标范围无法确定、仓库外写入、生产、凭据或系统配置、不可逆变化、大规模数据删除、付费服务和未授权发布等高风险边界询问或阻断。force push 始终禁止。

## 原生工程纪律

- Bugfix：稳定复现、证据、根因、最小安全修复、回归测试和影响检查。
- 测试：按项目原生结构和变更风险选择回归、TDD、契约、Negative Case、E2E、Build 或其他有效验证。
- Review：仅公共接口/协议/持久化、安全/权限、并发/资源生命周期、数据迁移、大范围跨模块重构、发布/合并准备或用户明确要求时强制独立审查。
- Verification：真实命令、完整退出码与 Acceptance–Evidence 映射继续是完成声明的依据。

## V9.0 后续收口

V9.0 删除旧的第三方方法执行链和重复认知型 module，将测试证据发现迁入 Wizard 内部运行时，并规定无真实 subagent 能力时默认回退单 Agent 连续执行。当前合同请直接阅读 V9.0 发布说明。
