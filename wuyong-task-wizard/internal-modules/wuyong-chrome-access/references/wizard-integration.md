# Wizard Integration

`wuyong-chrome-access` 是 task-wizard optional route skill，不是 public menu item。

适用入口：

- 3. 分析代码：用户明确要求查看已登录页面或下载授权文件用于只读分析。
- 5. 开发大项目 / 长任务：当前 active slice 需要用户授权的前台页面观察或下载。
- 6. 承接已有任务：只读事实重建需要用户授权的前台浏览器观察。

普通 wizard 1-6 route 不默认启用 chrome access。必须有 explicit chrome access request、allowed URL/domain、artifact root 和 Policy Decision。

v0.2 optional route summary 还应说明：

- worker credential sanitizer 已启用，worker 只能接收 redacted artifact links / manifests。
- artifact root guard 已启用；raw observation、visible text、download 文件和 manifest 不得写入 `codex_context`。
- `capture-visible-text` 和 `finalize-download` 都需要显式 request policy。
- adapter capability report 可用于说明当前 host 是 implemented 还是 manual fallback。
