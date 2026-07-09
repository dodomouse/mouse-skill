# Allowed Actions

默认允许 action：

- `activate-chrome`
- `navigate`
- `wait`
- `copy-visible-text`
- `screenshot`，仅当 `allow_screenshot=true`
- `download-file`，仅当 `allow_download=true` 且下载 URL 明确授权

`click`、`type`、`hotkey` 在 request 的 `allowed_actions` 中出现且 `requires_user_confirmation=true` 时允许；`allow_click` / `allow_type` 是兼容字段，不再作为额外默认限制。

默认禁止：

- form submit
- upload
- purchase
- send message
- delete
- destructive action
- hidden background browsing
