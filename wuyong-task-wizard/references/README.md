# wuyong-task-wizard References

这些 references 只服务于任务入口向导；它们解释分类、风险、授权、可选运行时准入、验证和最终报告，不把 native execution 描述成 Wizard 自身职责。

- `question-bank.md`：分层问题库，英文标识为 question bank。
- `task-classification.md`：按任务事实选择 Direct Execution、Managed Workflow 或 takeover 的内部分类。
- `risk-matrix.md`：变更类型、风险等级、测试方式和独立 Review 触发条件。
- `managed-workflow-trigger.md`：Optional Runtime Admission 的精确触发与 Direct fallback。
- `legacy-input-normalization.md`：已移除能力名称的输入归一化，不建立外部执行路径。
- `routing-matrix.md`：用户输入到内部执行能力和当前对话动作的路由。
- `takeover-protocol.md`：承接已有 Codex / 无上下文任务的冻结、只读快照、意图重建和最小冲突处理协议。
- `platform-support.md`：先检测运行平台，再选择 macOS、Windows 11 或 Linux 的安装、自检与健康检查命令。
- `root-storage-layout.md`：仅供持久化 route 使用的 CONTEXT_ROOT、ARTIFACT_ROOT、KNOWLEDGE_ROOT layout、existing governance、migration proposal 和初始化规则。
- `context-compression-feedback.md`：observational context compression 的 `need_full_output` 反馈、raw artifact 追溯和短状态输出规则。

读取原则：默认不加载任何 reference。只有当前决策确实需要对应细节时才按需读取；优先使用用户输入、仓库规则和只读证据完成判断。普通 Direct Execution 不为计划、阶段继续、任务编号或持久化提问；只有真实冲突或高风险边界无法自行消解时，才提出一个最小问题。
