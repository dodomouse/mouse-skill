# Privacy And Auth Boundary

Chrome 登录态可被用于前台页面访问，但不能被导出。

- raw credential 不写 prompt。
- raw credential 不写 worker request。
- raw credential 不写 final report。
- raw credential 不写普通 artifact。
- raw observation 只写 `ARTIFACT_ROOT`。
- `codex_context` 只写 context-safe summary 和 artifact links。
- v0.2 起所有写 artifact 的命令必须先通过 artifact root guard；禁止写入 `codex_context`、`.git`、`wuyong-task-wizard/internal-modules/wuyong-chrome-access/` skill source 或 repo source 普通路径。
- `capture-visible-text` 可产生 raw visible text，但全文只能写入 `ARTIFACT_ROOT`；summary 必须限制长度并 redacted credential-like markers。

如用户要求 raw credential export，返回 `raw_credential_export_blocked`。
