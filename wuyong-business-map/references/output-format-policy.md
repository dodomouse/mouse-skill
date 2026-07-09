# Output Format Policy

本 skill 的叙述型规则、skill 说明和报告使用 Markdown。结构化产物可以使用 JSON、JSONL、YAML、CSV 或 SQLite，具体由目标知识库配置决定。

默认输出：

- plan：无 root、无授权或目标结构未知。
- proposal：建议新增或修改 source、claim、ontology、page、graph、doc。
- validation report：只读检查结果。
- patch plan：授权写入前的文件级修改计划。

正文规则：

- public 输出必须列 source_id 和 claim_id。
- internal 输出可以引用 internal source，但不得默认转为 public。
- review_required 内容必须标明待审，不得写成确定事实。
- excluded_content 必须列出因权限、质量、来源或验证不足而排除的内容。
