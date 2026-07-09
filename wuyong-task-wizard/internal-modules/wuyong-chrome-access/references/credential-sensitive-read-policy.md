# Credential-Sensitive Read Policy

允许：

- credential presence：`unknown` / `likely-present` / `not-observable`
- redacted metadata
- domain 和 expiry 等非 secret metadata
- synthetic metadata hash
- auth context inference：`page-authenticated` / `login-required` / `unknown`

禁止：

- raw cookie export
- raw token export
- password field read
- localStorage raw value export
- sessionStorage raw value export
- authorization header read
- Chrome profile copy
- 用 token 组装 API request
- 把 raw credential marker 放入 worker prompt、notes、context、source_refs、artifacts、extra_payload 或 allowed_inputs

如果普通 foreground adapter 无法安全读取 redacted metadata，返回 `credential_inspection_not_supported` 或 `manual_confirmation_required`。

v0.2 worker sanitizer 要递归扫描 worker request；`forbidden_inputs` 是唯一允许出现 raw credential 名称的声明字段。扫描命中时返回 `worker_raw_credential_input_blocked`，且不得写 `readonly-worker-request.json`。
