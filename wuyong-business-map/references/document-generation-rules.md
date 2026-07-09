# Document Generation Rules

文档类型可以由目标知识库配置，例如：

- 使用手册
- SDK / API 手册
- 解决方案
- 操作指南
- 培训材料
- 内部 FAQ
- 竞品 / 外部对象对比
- 项目交付文档
- 审核报告
- 知识图谱导览

规则：

- public 输出不能使用 internal_only / restricted source。
- 参数必须有 source_id。
- review_required 不能写成确定结论。
- code_analysis 只能进入内部草稿或待验证清单。
- 外部对象对比必须列 source_id、captured_at、review_status。
- 销售材料必须区分事实、卖点、内部提示、不可承诺事项。
- 文档末尾必须生成 sources、claims、review_required、excluded_content。
