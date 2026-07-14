# Project Test Root Contract

`wuyong-optimize-test` 的目标工程 canonical 测试根目录固定为 `<IMPLEMENTATION_ROOT>/test`。框架 adapter 不得取消、替代或迁移这个项目级根。

规则：

- 已存在 `test/` 时复用，不覆盖、不迁移。
- 不存在 `test/` 时非破坏性创建 `README.md`、`test-manifest.json`、`cases/`、`fixtures/`、`unit/`、`integration/`、`regression/`、`e2e/`、`reports/`。
- 已存在 `tests/`、`src/test/` 等历史目录时不搬迁；`detected-only` 时只登记兼容信息，经项目配置、runner 配置或用户确认后才可升级为 adapter 的 native location。
- 只有项目配置、runner 配置或用户确认支持的原生目录才能登记为 `confirmed_native_location`；它只影响 runner discoverability / command mapping。
- 扫描猜到的 `detected-only` 目录不能满足 Test Co-change Gate，也不能直接产生 pass。
- `IMPLEMENTATION_ROOT` 无法确定、路径不存在、不是目录或缺少项目标记时，状态为 `blocked`；只有显式 `--allow-create-root` 才允许创建不存在的 implementation root。
- 测试文件路径必须解析在 `<IMPLEMENTATION_ROOT>/test` 内，`test/../...`、绝对路径和逃逸路径都必须 `blocked` 或 `fail`。
- raw test output 不写入 `test/README.md` 或 Markdown context，只登记 artifact link。
