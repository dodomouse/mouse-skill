# Trusted Command Runner

`assets/runtime/trusted_command_runner.py` 是 Verification Gate 的执行锚点，`foundationctl.py verification run-and-evaluate` 是生产调用入口。

- 入口严格校验 execution contract，把 planned `argv` 与调用方结果分离，拒绝未知字段、`command` alias、预填 `command_results` 或 `evidence`。
- 可信宿主必须另外提供 `repository_root`；解析后的 `cwd` 必须位于其中。execution contract 只描述验收和计划命令，不授予 Git 写入、发布、生产、凭据、系统配置或破坏性操作权限。
- 执行前应用确定性的仓库验证命令策略：阻断 shell、解释器 inline eval、Git 写命令、发布/部署/包变更、生产/凭据/网络/容器工具和破坏性系统命令；被阻断的命令只能得到 `blocked`，不能成为 `pass`。
- 工具族使用显式 verification subcommand profile；`npm exec`、`npx`、`cargo run`、`dotnet run` 等 meta-execution 被阻断。Python 绑定当前可信宿主解释器；其他工具只接受受控 PATH 解析结果，并拒绝仓库内 executable shadow。canonical `repository_root` 进入 opaque capability context。
- argv policy 不是 OS sandbox。仓库自己的 test/build 定义仍是可执行代码，宿主环境与 PATH 属于可信边界；不得把该策略描述成“任意仓库代码无副作用”的证明。
- runner 在独立进程组中执行 argv，并通过流式 reader 持续排空合并的 stdout/stderr；内存与 evidence 最多保留 `MAX_OUTPUT_BYTES`，超限部分只标记 `output_truncated=true`，不会先无界收集再截断。
- 命令超时时，POSIX 终止整个 process group；Windows 以 `CREATE_SUSPENDED` 创建 leader，先原子绑定 kill-on-close Job Object 再恢复执行，并在共享截止时间关闭 Job 终止整个进程树；仅在 Job 尚未建立的异常路径使用 `taskkill /T /F` 兜底。两端都等待 reader 和进程退出后才返回。
- evidence 以 exclusive create 写入唯一文件；POSIX mode 固定为 `0600`，Windows 在创建时使用禁止继承的 owner-only DACL；失败的部分文件会清理。
- runner 读取完整且未截断的输出并执行显式确定性 oracle；写入 evidence 不是“输出已检查”的替代品。
- `pass` 要求 `returncode=0`、`output_captured=true`、`output_truncated=false` 和 `oracle_status=pass`。`output_encoding` 记录严格解码实际使用的 UTF-8 或宿主代码页；无法严格解码时为 `undetermined`，结果不得为 `pass`。
- 只支持 `output_contains`（required `all`、forbidden `none`、显式 `ignore_case`）与 `json_equals`。不执行调用方正则，避免 ReDoS。
- runner 将记录绑定到不可序列化 opaque capability；Gate 同进程复验命令、oracle 状态、evidence 路径和 SHA-256。
- evidence 文件名绑定 verification context、command id 和唯一 run nonce，重复运行不会覆盖旧证据。
- Direct Execution 在 Gate 完成 hash 复验后清理临时 evidence；持久 evidence 必须位于显式 `ARTIFACT_ROOT` 内。
- 裸 Gate、环境变量、序列化 receipt、worker/cache/self-report 和跨进程恢复没有完成权限。

威胁边界是受信任宿主进程；本机制不声称抵御已能在该进程内执行任意 Python 代码的攻击者。
