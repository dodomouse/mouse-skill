# Foreground Control Contract

`wuyong-chrome-access` 只控制用户可见的普通 Chrome 窗口。

- 不启动静默后台浏览。
- 不要求 remote debugging。
- 不提供 browser-facing endpoint。
- 不启动 HTTP server。
- 不恢复旧 browser UI。
- 不启动旧 worker control plane。

如果平台 adapter 不可用，必须返回 `manual_fallback_required` 或 `chrome_foreground_access_unavailable`，不能伪造 page observation。
