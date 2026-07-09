# Framework Adapter Policy

如果目标工程 runner 不识别 `test/`：

- 仍创建 `test/README.md` 和 `test/test-manifest.json`。
- 在 report 中记录 `runner_gap`，说明 runner 不能直接发现 `test/` 下用例。
- 优先用 `wuyong-ci-adapter` 发现现有 test/lint/build 命令。
- 必要时生成适配命令或配置建议，但不自动修改依赖、全局配置或 lock file。
- 没有真实 runner 输出时不能伪造 pass。

只有用户明确授权并通过 Slice Contract / Policy Decision，才可修改 runner 配置。
