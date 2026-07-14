# Framework Adapter Policy

如果目标工程 runner 不识别 `test/`：

- 仍创建 `test/README.md` 和 `test/test-manifest.json`。
- 在 report 中记录 `runner_gap`，说明 runner 不能直接发现 `test/` 下用例。
- 优先用 `wuyong-ci-adapter` 发现现有 test/lint/build 命令。
- 只有项目配置、runner 配置或用户明确确认的路径可标记 `confirmed_native_location`；adapter 将 canonical `test/**` case / manifest 映射到原生命令或可审查镜像，不改变 `<IMPLEMENTATION_ROOT>/test` 的 ownership。
- 仅靠目录扫描发现的路径必须标记 `detected-only`；它只能产生建议或 `conditional-pending|unverified`，不能 pass。
- 必要时生成适配命令或配置建议，但不自动修改依赖、全局配置或 lock file。
- 没有真实 runner 输出时不能伪造 pass。

只有用户明确授权并通过 Slice Contract / Policy Decision，才可修改 runner 配置。
