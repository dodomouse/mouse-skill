# codexmgr

`codexmgr` 是本仓 V6.2 新增的本地 Codex Manager 雏形。它只在本机工作，通过全局 `TASK_CONTEXT_ROOT/codexmgr/codexmgr.sqlite3` 记录 Codex 进程、habit 状态、任务队列、进度、结果和安全控制 metadata。

它不是新的公开入口，不新增 `wuyong-task-wizard` 菜单项，不直接执行 shell、git、tmux、browser、写文件、测试、commit 或 push。队列任务不是执行授权；Codex 执行前仍需通过 Resume / Habit / Policy / Verification gates。

## SQLite

默认数据库路径：

```text
<TASK_CONTEXT_ROOT>/codexmgr/codexmgr.sqlite3
```

root 解析优先级：

1. 显式 `--task-context-root`
2. `WUYONG_TASK_CONTEXT_ROOT`
3. `TASK_CONTEXT_ROOT`
4. `$HOME/.wuyong/task-context`

普通父目录会解析为 `<父目录>/wuyong-context-task`；已是 `wuyong-task-context`、`wuyong-context-task`、`task-context`、`.wuyong-task-context`、`.wuyong-context-task`、`.task-context` 或已包含 `registry/` / `tasks/` 的目录会直接使用。旧 `CODEX_HOME/wuyong-task-context` 只作为 legacy 迁移候选，不再是默认 root。

数据库初始化以 `codexmgr/backend/codexmgr/migrations/` 为执行源，按文件名顺序记录到 `schema_meta`；`schema.sql` 是当前完整 schema snapshot。后续 schema 变更必须新增 migration，并更新 snapshot，`scripts/run_codexmgr_schema_snapshot_selftest.py` 会校验两者结构一致。`codexmgr/backend/pyproject.toml` 显式打包 `schema.sql` 和 `migrations/*.sql`，`scripts/run_codexmgr_package_data_selftest.py` 校验 source/editable 资源可读，`scripts/run_codexmgr_package_wheel_selftest.py` 校验非 editable wheel artifact 也包含这些 SQL 文件。

## CLI 示例

```bash
python3 codexmgr/scripts/codexmgr_client.py init-db --task-context-root <root>
python3 codexmgr/scripts/codexmgr_client.py register-process --task-context-root <root> --role worker --wizard-enabled 1 --habit-enabled 1 --habit-mode lite --cwd <cwd>
python3 codexmgr/scripts/codexmgr_client.py append-task --task-context-root <root> --description "任务描述" --priority 80
python3 codexmgr/scripts/codexmgr_client.py reserve-next --task-context-root <root> --process-id <process_id> --role worker --run-id <run_id>
python3 codexmgr/scripts/codexmgr_client.py write-progress --task-context-root <root> --process-id <process_id> --queue-id <queue_id> --task-progress "60%: 已完成 schema" --current-progress "正在验证" --progress-percent 60
python3 codexmgr/scripts/codexmgr_client.py write-result --task-context-root <root> --process-id <process_id> --queue-id <queue_id> --outcome done --summary "已完成" --verification-status pass --completion-decision completed
python3 codexmgr/scripts/codexmgr_client.py poll-command --task-context-root <root> --process-id <process_id> --role worker
python3 codexmgr/scripts/codexmgr_client.py ack-command --task-context-root <root> --process-id <process_id> --command-id <command_id>
python3 codexmgr/scripts/codexmgr_client.py complete-command --task-context-root <root> --process-id <process_id> --command-id <command_id> --result-json '{}'
```

`register-process` 默认不读取 git branch / head。只有显式加 `--capture-git-env` 时才写只读环境快照中的 `git_branch` / `git_head`；这不是任务执行授权，也不会让 codexmgr 执行 git 任务。wizard / habit-enabled 进程不再要求显式提供 `--display-name`；该值只是可选显示 metadata，缺省时 codexmgr 使用自动编号，任务 / 会话命名由 `yongcodex` 或外层运行时管理。

### Delegation evidence metadata

CodexMgr 只记录真实委派与冲突证据，不决定固定 Agent 数量，也不把
`agent_floor`、`baseline_target_agent_count`、`desired_target_agent_count` 或
`effective_target_agent_count` 用作调度、准入或完成条件。这些旧列仅为已有
SQLite 数据库提供读取兼容。

真实并发 work unit 至少记录：

```yaml
work_unit_id:
owned_paths:
dependencies:
acceptance:
assignment_id:
runtime_agent_id_or_spawn_call_id:
integration_owner:
status:
result_reference:
```

只有 owned paths 无冲突、dependency 已满足的独立 work units 才能并行。
没有真实 subagent 能力时，默认记录 `single_agent_fallback` 并继续执行；
只有显式 `real_parallel_required=true` 才允许记录 `blocked`。

```bash
python3 codexmgr/scripts/codexmgr_client.py list-habit-runs --task-context-root <root>
python3 codexmgr/scripts/codexmgr_client.py list-habit-agents --task-context-root <root> --habit-run-id <habit_run_id>
```

SQLite 不保存 raw agent output。前端只读展示 delegation mode/status、真实
active/peak observations、work unit、assignment evidence 和 path conflict；
不提供 spawn / kill agents 的执行按钮。

### Host Delegation embedding

`add-habit-agent` 和 `complete-habit-agent` CLI 只记录非权威 observation。
CLI 参数、JSON evidence 或数据库字段不能构造 Host capability，因此这些记录
不能满足 `real_parallel_required`。

生产 embedding API 是
`codexmgr.services.host_delegation_adapter.HostDelegationAdapter`。它只接受
可选 native `_codex_host_delegation` Provider 创建的 binding，并要求
`record_assignment()` / `record_result()` 分别消费真实 Host 签发的单次
attestation。仓库本身不包含该 Provider；宿主未提供时 adapter 明确返回
`unavailable/blocked`，不得用 Python 构造器或测试对象冒充真实 spawn。

该 adapter 不是 CLI、HTTP API 或跨进程凭据格式。纯 Python 同进程对象不能
构成针对同进程任意代码的安全边界，因此 authority 也禁止由应用代码直接构造。

## 启动方式

### 后端 API only

```bash
python3 codexmgr/scripts/run_codexmgr.py --task-context-root <root>
```

默认绑定 `127.0.0.1:8766`，本机访问不需要 token。
如果已经手动构建 `codexmgr/frontend/dist`，可加 `--serve-frontend` 由同一个本地 FastAPI 进程静态服务前端；如果 `dist` 不存在，只提示手动 `npm run build`，不会自动安装依赖或运行 npm。

### 一键 static

macOS 专用:

```bash
bash codexmgr/scripts/start_codexmgr.command --task-context-root <root> --mode static --build-frontend --open
```

Linux / 通用 POSIX:

```bash
bash codexmgr/scripts/start_codexmgr.sh --task-context-root <root> --mode static --build-frontend --open
```

Windows PowerShell:

```powershell
.\codexmgr\scripts\start_codexmgr.ps1 --task-context-root <root> --mode static --build-frontend --open
```

`static` 模式启动后端 API，并服务已经存在或本次 `--build-frontend` 生成的 `codexmgr/frontend/dist`。缺少前端依赖时不会自动安装；只有显式加 `--install-frontend-deps` 才安装前端依赖，存在 `package-lock.json` 时运行 `npm ci`，否则运行 `npm install`。后端启动时会默认删除 1 小时前 `status='completed'` 的 Codex 进程及其 SQLite 运行态关联数据，避免长期运行后 metadata 膨胀；`running`、`available`、未超过 1 小时的 `completed` 进程会保留。

### dev 模式

macOS 专用:

```bash
bash codexmgr/scripts/start_codexmgr.command --mode dev --install-frontend-deps --open
```

Linux / 通用 POSIX:

```bash
bash codexmgr/scripts/start_codexmgr.sh --mode dev --install-frontend-deps --open
```

Windows PowerShell:

```powershell
.\codexmgr\scripts\start_codexmgr.ps1 --mode dev --install-frontend-deps --open
```

`dev` 模式同时启动后端 API 和 Vite dev server，并设置 `VITE_CODEXMGR_API=http://127.0.0.1:<backend-port>`。后端只允许对应本地 Vite 端口作为 CORS origin。

macOS 专用脚本只是本机包装器：`start_codexmgr.command` 代理到 `start_codexmgr_macos.sh`；后者只检查当前系统是 macOS，选择 `python3` / `python`，再透传参数给 `start_codexmgr.py`。它不自动安装依赖、不绕过 local-only、CORS、队列安全或 control command 禁止执行边界。

### 停止 codexmgr

优雅关闭默认端口上的本机 codexmgr：

```bash
python3 codexmgr/scripts/stop_codexmgr.py --port 8766
```

macOS / Linux 包装器：

```bash
bash codexmgr/scripts/stop_codexmgr.sh --port 8766
```

macOS Finder 可双击的包装器：

```bash
bash codexmgr/scripts/stop_codexmgr.command --port 8766
```

Windows PowerShell：

```powershell
.\codexmgr\scripts\stop_codexmgr.ps1 --port 8766
```

`stop_codexmgr.py` 只根据本机进程命令行和端口识别 `run_codexmgr.py` / `start_codexmgr.py`，发送优雅终止信号并等待退出；它不删除、不打开、不迁移、不 truncate SQLite 数据库。若进程未在 `--timeout` 内退出，脚本返回 `blocked`，不会默认升级为强制 kill。可先用 `--dry-run --json` 查看会匹配哪些进程。

## Frontend

前端在 `codexmgr/frontend/`，使用 Vite + React。它展示 Dashboard、Processes、Task Queue、Results 和 Settings，并调用本地 API。进程控制台支持按进程名搜索，并按父进程和进程状态过滤。页面必须显示队列安全提示，不展示 raw logs，不展示 transcript overlay。

API client 对 `GET` / `HEAD` 默认不加 `Content-Type`，减少 dev 跨端口访问的 CORS preflight；runtime events 通过 `src/api/events.ts` 合并并只保留最新 500 条。`scripts/run_codexmgr_frontend_build_selftest.py` 默认只在已有 `node_modules` 时跑 `npm run build`；`--run` 或 `CODEXMGR_RUN_FRONTEND_BUILD=1` 会先跑 `npm ci`，`--require` 或 `CODEXMGR_REQUIRE_FRONTEND_BUILD=1` 会把缺 Node/npm、缺 lockfile、安装或构建失败都视为失败。`run_all_checks.py --include-frontend-build` 使用 run 模式，`--require-frontend-build` 使用 strict 模式。

手动开发模式：

```bash
cd codexmgr/frontend
npm ci
npm run dev
```

## 安全边界

- 只允许本机访问，不开放 LAN / 公网。
- 不使用本地 token；访问控制依赖 loopback client、localhost Host、CORS 和禁止执行型 control command 的服务边界。
- SQLite 不保存 secret、cookie、password、private key、raw log、terminal transcript、trace payload 或 screenshot payload。
- raw evidence 仍进入 `ARTIFACT_ROOT`；SQLite 只存 metadata、summary 和 artifact links。
- 不展示 transcript overlay。
- control command 只能是 metadata，禁止 shell/git/tmux/browser/write_file/test/commit/push/run_test。

`scripts/run_codexmgr_web_localonly_selftest.py` 和 `scripts/run_codexmgr_api_security_selftest.py` 依赖 `codexmgr/backend[test]`。本地缺少 FastAPI TestClient / httpx 等外部测试依赖时默认 `SKIP`；设置 `CODEXMGR_REQUIRE_API_TEST_DEPS=1` 时缺依赖会失败。codexmgr 内部 import error 始终失败，不会被当作可选依赖缺失跳过；API helper selftest 会分别报告 synthetic 覆盖和真实依赖加载状态。
