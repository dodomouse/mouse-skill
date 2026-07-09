# Completion Status Policy

状态判定：

- `pass`：行为改动有对应测试更新，并且验证命令有真实 `codex_artifact` evidence。
- `cochange_present`：每个行为改动都有 source/test mapping，但尚未记录验证 evidence；不是最终 pass。
- `needs_verification`：共变更已出现但还需要验证命令和 artifact evidence。
- `conditional-pending`：存在 `package.json`、Dockerfile、migration、lock file 等需要人工分类的文件，即使已有测试也不能最终 pass。
- `partial`：有测试计划或部分记录，但缺验证、缺分类或存在 runner gap。
- `blocked`：缺少 root、写入边界、manifest 可读性或用户决策。
- `unverified`：没有测试命令 evidence。
- `waived_by_user`：用户明确放弃测试；必须记录 waived scope，不能写 fully verified。
- `not-applicable`：docs-only 或 artifact-only 改动。

完成声明必须列出 changed code files、actual test updates、verification command、evidence links 和 gaps。
