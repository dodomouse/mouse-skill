# Download Policy

下载必须满足：

- `allow_download=true`
- `requires_user_confirmation=true`
- `explicit_download_urls` 非空，或 requested URL 本身被明确作为下载 URL 授权
- URL 匹配 `allowed_domains` 或 `allowed_url_prefixes`
- 输出写入 `ARTIFACT_ROOT`
- 产出 `download-manifest.json`

默认阻断高风险扩展名：

```text
.exe .msi .dmg .pkg .sh .bat .cmd .ps1 .js .jar .zip .tar .gz .7z .rar
```

默认阻断状态为 `high_risk_download_blocked`。

如果需要 Chrome 登录态下载，只能 foreground-assisted：打开下载 URL，让 Chrome 自己使用登录态下载，然后要求用户提供 downloaded file path 或人工确认。不能用 cookie/token 构造请求。

## finalize-download

v0.2 新增 `finalize-download`，用于把用户确认的 downloaded file 导入 `ARTIFACT_ROOT`：

- 先校验原始 request 的 download policy。
- `downloaded-file` 必须存在且是普通文件。
- `downloaded-file` 不得位于 `codex_context`、`.git` 或 skill source。
- 高风险扩展名仍默认 blocked，除非 request 明确 `allow_high_risk_download=true`。
- 文件复制到 `<ARTIFACT_ROOT>/chrome-access/<access_id>/downloads/`。
- `download-manifest.json` 记录 filename、size、sha256、redacted source basename、source 和 credential export=false。
- 不读取文件正文到 context，不执行、不上传、不解压。
