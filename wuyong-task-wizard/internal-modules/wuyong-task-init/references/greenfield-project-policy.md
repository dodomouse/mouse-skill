# Greenfield Project Policy

新工程与已有工程使用相同五个 schema，不建立平行格式。模块复用
新工程初始化的安全规则：

- 目标目录必须已存在且位于用户给出的绝对规范化路径；
- 不自动 `git init`、安装依赖、生成产品骨架、commit、push 或创建 PR；
- 不猜技术栈、命令、CI 或源码目录；
- 空工程的语言、framework、build/test/run 命令保持空并标记 `review_required`；
- 不覆盖任何已有文件；
- 当前初始化任务直接创建或合并 `AGENTS.md` managed section；可无歧义修复 marker 时先生成
  hash 命名备份再修复，用户内容边界真歧义时才阻断；
- 没有统一术语或 Decision Record 来源时只在画像中保留空引用，不创建空
  `CONTEXT.md`、glossary、ADR 或 decisions 文件；
- 最终仍生成与 existing-project 相同的项目画像、范围、验证、命令和 manifest。

旧 agent-friendly scaffold 是兼容输入；新的 project-init 路由拥有项目约束初始化语义。
