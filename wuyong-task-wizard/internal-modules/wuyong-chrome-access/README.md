# wuyong-chrome-access

`wuyong-chrome-access` 是前台普通 Chrome 访问适配器。它服务于用户显式授权的 optional route：使用用户可见的普通 Chrome 窗口和当前登录态访问指定页面，在授权域名内执行普通前台交互，并把页面观察、下载清单和凭据敏感只读摘要写入 artifact root。

v0.2 hardening 聚焦安全闭环：worker credential sanitizer、artifact root guard、gated visible text capture、download finalization 和 adapter capability report。它仍不是 browser control-plane。

## 最小命令

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py status --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py adapter-capabilities --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py validate-request --request request.json --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py observe-foreground-page --request request.json --artifact-root /tmp/artifacts --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py capture-visible-text --request request.json --artifact-root /tmp/artifacts --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py run-action-plan --request request.json --action-plan action-plan.json --artifact-root /tmp/artifacts --user-confirmation-token explicit-token --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py finalize-download --request request.json --downloaded-file /path/to/file --artifact-root /tmp/artifacts --format json
```

## 安全边界

- 只控制 foreground visible Chrome。
- 不要求 remote debugging。
- 不导出 raw cookie/token。
- 不读取 password fields。
- 不读取 localStorage/sessionStorage raw values。
- 授权域名内的普通 `click`、`type`、`hotkey` 使用 `allowed_actions` + 用户确认授权。
- Windows foreground adapter 支持已运行 Chrome 的受限前台操作：打开授权 URL、复制可见文本、显式坐标点击、剪贴板粘贴输入和安全快捷键；交互动作必须在同一个 action plan 内先执行授权 `navigate`。
- 不自动提交表单、不购买、不删除、不发消息。
- 下载必须匹配 explicit URL/domain policy。
- 用户确认的下载文件必须通过 `finalize-download` 复制到 `ARTIFACT_ROOT`，并记录 size / sha256。
- worker 只能收到 redacted artifact links 和 manifests。
- worker request 在写入 artifact 前递归扫描 raw credential marker；不能包含 raw cookie/token、authorization header、password、storage raw value 或 Chrome profile。
- artifact root guard 会阻止写入 `codex_context`、`.git`、skill source 或 repo source。
- visible text 全文只写 `ARTIFACT_ROOT`，summary 必须 redacted。

## Artifact 路径

默认路径形态：

```text
<ARTIFACT_ROOT>/chrome-access/<access_id>/
```

`codex_context` 只能保存摘要和 artifact links，不能保存 raw observation、download contents 或 credential material。

## 验证

```bash
bash wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/self-test.sh
python3 scripts/run_chrome_access_selftest.py
```
