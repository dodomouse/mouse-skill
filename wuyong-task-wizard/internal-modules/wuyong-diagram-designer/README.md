# wuyong-diagram-designer

通用内部图形生成与编辑模块。它由 `wuyong-task-wizard` lazy load，不是公开 Skill。

主要产物：

- `<name>.diagram.json`：可版本化的 `DiagramSpec`。
- `<name>.svg`：确定性渲染的可编辑 SVG。
- `<name>.html`：可浏览预览页。
- `<name>.validation.json`：验证报告。
- `<name>.manifest.json`：产物清单。
- 可选 `<name>.mmd`、`<name>.dot`；PNG 只在未来 adapter 可用且用户明确要求时生成。

本模块不绑定具体业务名称。任何业务词只来自用户输入或已有 `DiagramSpec` 内容。
