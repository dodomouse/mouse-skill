# wuyong-task-wizard References

这些 references 只服务于任务入口向导。

- `question-bank.md`：分层问题库，英文标识为 question bank。
- `task-classification.md`：任务大小和执行模式分类，英文标识为 task classification。
- `routing-matrix.md`：用户菜单到内部执行能力和当前对话动作的路由，英文标识为 routing matrix。
- `takeover-protocol.md`：承接已有 Codex / 无上下文任务的冻结、只读快照、意图重建和用户决策协议。
- `platform-support.md`：macOS、Windows 11 和 Linux 的安装、自检、健康检查命令与路径规则。
- `root-storage-layout.md`：CONTEXT_ROOT、ARTIFACT_ROOT、KNOWLEDGE_ROOT 的 project_slug / task_id / run_id layout、existing governance、migration proposal 和初始化规则。
- `context-compression-feedback.md`：observational context compression 的 `need_full_output` 反馈、raw artifact 追溯和短状态输出规则。

读取原则：先用用户已给信息判断，只有缺少关键输入时才提问；每轮最多问 5 个中文编号选项或关键问题。
