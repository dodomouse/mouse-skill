# Test Co-change Policy

行为相关代码改动必须同步新增或更新测试。

默认必须补测试：

- `*.py`, `*.js`, `*.ts`, `*.tsx`, `*.vue`, `*.java`, `*.kt`, `*.go`, `*.rs`, `*.cpp`, `*.c`, `*.h`, `*.hpp`, `*.cs`, `*.sql`
- 路径包含 `src/`, `app/`, `backend/`, `frontend/`, `electron/`, `server/`, `client/`, `core/`, `runtime/`

默认不要求补测试：

- `README.md`, `docs/`, `*.md`, `*.png`, `*.jpg`, `codex_context/`, `codex_artifact/`, `output/`

需要人工判断：

- `package.json`, `pom.xml`, `build.gradle`, `vite.config.ts`, `webpack.config.js`, `docker-compose.yml`, `Dockerfile`
- migration files 和 lock files

需要人工判断且没有测试时，不能 pass；应为 `needs_classification`、`partial` 或 `unverified`。

有行为改动时，不能只检查“是否存在任意测试文件”。每个行为 source file 都必须映射到至少一个新增或更新的 `test/` 文件；未映射的 source file 必须进入 `missing_source_mappings`。

原生 runner 目录只有在 `confirmed_native_location` adapter 中才可辅助执行；`detected-only` 发现不能制造 actual test update、source-test mapping 或 pass。Canonical manifest/evidence ownership 仍在 `<IMPLEMENTATION_ROOT>/test`。
