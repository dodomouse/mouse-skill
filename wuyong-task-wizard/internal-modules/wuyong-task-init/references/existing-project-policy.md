# Existing Project Policy

已有工程按以下顺序编排：

```text
识别工程与子仓库
→ 读取现有规则、README、构建/包配置和 CI
→ 在 allowed/no-touch/unreadable 边界内检测语言与真实命令
→ 生成 code-map / business-map 请求
→ 建立项目画像、范围建议、命令目录和验证配置
→ 获授权后合并 AGENTS 受管理区域
→ 事务写入并验证
```

产品源码、测试源码和构建配置均为只读证据。已有 task-init-owned 文件只有在 manifest
摘要匹配时才能更新；没有所有权证据的同名文件不覆盖。无关 Dirty 文件可以保留并报告，
目标文件冲突或不能安全合并时返回 `dirty_target_conflict|existing_target_conflict`。

已有统一术语文件按 `role/authoritySource` 进入项目画像：有效 Business Map 是
projection 的权威来源，用户维护领域文档是 authoritative input；原文件保持只读。
完整 Decision Record 只进入引用投影。
不完整 Decision Record 只标记 `review_required`，不得由 project-init 自动补齐。
