# Click Path Model

点击路径用于 Codex / Playwright / agent-browser / webapp-testing 执行计划。

每条路径包含：

- Scenario
- Actor
- Business Goal
- Preconditions
- Navigation Path
- Step No.
- User Instruction
- Locator Hint
- Input Data
- Wait Condition
- Expected Result
- Evidence
- Status: verified / partial / blocked / unverified

等待条件示例：

- URL change
- visible selector
- networkidle
- toast visible
- modal opened / closed
- table row updated
- request finished

约束：

- `click` 默认表示左键普通点击；不要生成右键、context menu、secondary click 或桌面热键步骤。若用户材料明确要求此类动作，只能标记为 `manual_only` / `blocked_until_explicit_desktop_input_authorization`，不得生成可直接执行的 Playwright、browser 或 agent-browser 动作；任何超出左键普通点击的输入都必须先经过 Policy Decision。
- 不要直接把 API smoke 冒充 UI 验收。
- 动态页面每一步都要写清等待条件。
- 缺失定位方式、输入数据、权限或起始状态时标记 blocked 或 unverified。
