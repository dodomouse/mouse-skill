# Allowed Actions

默认允许 action：

- `activate-chrome`
- `navigate`
- `wait`
- `copy-visible-text`
- `screenshot`，仅当 `allow_screenshot=true`
- `download-file`，仅当 `allow_download=true` 且下载 URL 明确授权

`click`、`right-click`、`context-menu`、`double-click`、`type`、`hotkey` 在 request 的 `allowed_actions` 中出现时允许，不需要 confirmation token；`allow_click` / `allow_type` 是兼容字段。

Adapter 不接受未实现的 semantic action 名称。当前任务明确要求的 form submit、upload、测试消息或测试对象删除，由 Wizard 编译为上述真实 primitives，不要求 confirmation token。

真实风险继续交给统一 Policy，再由 Wizard 编译为 primitives：

- purchase
- payment
- production mutation
- irreversible external action
- hidden background browsing

OpenTest/AutoTest 产品页面禁止通过浏览器启动。
