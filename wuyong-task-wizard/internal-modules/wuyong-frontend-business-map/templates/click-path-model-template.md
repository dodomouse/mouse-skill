# Click Path Model

`click` 默认表示左键普通点击；右键、context menu、secondary click 或桌面热键步骤必须来自明确用户材料，并标记为 `manual_only` / `blocked_until_explicit_desktop_input_authorization`，不得输出可直接执行的 Playwright、browser 或 agent-browser 动作；任何超出左键普通点击的输入都必须先经过 Policy Decision。

| Scenario | Actor | Business Goal | Preconditions | Step No. | User Instruction | Locator Hint | Input Data | Wait Condition | Expected Result | Evidence | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  | 1 |  |  |  | visible selector / URL change / networkidle / toast / table row updated |  |  | verified / partial / blocked / unverified |
