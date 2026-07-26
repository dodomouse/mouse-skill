# Path Policy

## Path Boundary 与任务范围

```text
Path Allowed 不等于 Task In Scope。
```

Path Boundary 只回答某个路径能否访问或写入；Scope Lock 另行回答该文件是否应为当前
Acceptance 修改。`allowed_paths=src/` 不授权修改 `src/` 下任意文件。所有 Changed File
仍必须有 Acceptance 映射，并且 reason 只能是 `requested_change`、`required_support`
或 `test_for_requested_behavior`。命中 `no_touch` 或未授权任务前 Dirty File 时即使路径
允许也必须阻断。

Scope 路径必须是仓库相对 POSIX 路径；拒绝绝对路径和 `..`。`no_touch` 中以 `/`
结尾的项目递归覆盖全部子路径。预期文件外除确定性测试伴随文件和工具证明的真实
rename pair 外，普通生产或非确定性支持文件必须先通过 `authorize-expansion` 把用户
授权绑定到当前 Scope Session，再执行 `authorize-path`；
禁止创建 Session 时预加载扩围，也禁止文件变化后补授权。最终以真实 Git
`actual_changed_files` 为事实，调用者 Claim、同一 Acceptance 或 `required_support`
标签均不能扩大 Path Scope。

缺少 IMPLEMENTATION_ROOT、TASK_CONTEXT_ROOT、CONTEXT_ROOT、ARTIFACT_ROOT、KNOWLEDGE_ROOT、allowed paths 或 no-touch paths 时，默认 readonly、block 或 needs_user_decision。

禁止越权写 no-touch paths；禁止 raw evidence 进入 Markdown context。
