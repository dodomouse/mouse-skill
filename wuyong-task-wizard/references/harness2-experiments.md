# Harness² 基准实验

只在用户明确要求操作 Harness² 原版基准实验、环境检查或本地 Demo 时加载。讨论用途、安装本集成、
修改工具源码和普通工程任务均不自动启动实验。该工具不编辑 Wizard、Scope、Policy 或 Verification。
路由的 `harness2_experiment_plan` 只描述调用意图；Wizard 必须执行下面入口，不能将计划报告为已运行。

## 入口与分发

仓库入口为 `python scripts/harness2_tool.py`；随 Wizard 分发的独立入口为
`python <wizard-root>/internal-runtime/harness2-tool/harness2_tool.py`。
先调用 `status`，核对完整上游快照。解析顺序：

1. 显式 `--tool-root <directory>`。
2. `HARNESS2_TOOL_ROOT` 指定的独立安装目录。
3. 独立工具自身旁边的快照，或仓库的 `3rd-project/harness2`。

显式位置无效时失败，不静默改用另一版本。完整快照保留上游许可证、第三方运行器、文档和测试；
本地适配位于快照外。工具不属于五个必需 Provider，普通 Skill 安装不下载、安装或升级它。
copy 安装的 Wizard 不携带仓库快照；应在源仓库执行一次：

```text
python scripts/harness2_tool.py --target-root <new-independent-tool-directory> install
```

安装后设置 `HARNESS2_TOOL_ROOT`，或使用 `--tool-root`。安装目录必须是新目录；安装器不覆盖已有文件，
不修改 PATH、凭据或已安装 Skills。显式实验请求包含必要的普通本地准备授权；缺少工具时报告这个入口，
不得用别的实验框架替代或声称已执行。

## 自动执行

确认用户要求的是运行操作后，直接采用用户指定的 benchmark、subset、模型、mode、k、seed 和任务范围。
只问影响实验含义且无法从上下文确定的缺项；不重复索取已经给出的运行授权。
没有任务范围时先做 `run -- --dry-run` 预览；不要因“跑一个实验”默认为全量任务。
`--max-tasks` 是每领域上限；只运行一个任务还须选定单个领域。

所有包装器选项放在动作前，上游选项放在 `--` 后。`--workspace` 指向用户指定的独立实验目录；
未指定时可在当前工作区选择 `runs/harness2/<benchmark>-<mode>-k<k>`。首次准备会在该目录写入
`.harness2-code/`、`third_party/` 和归属清单；保留用户 `.env`，依赖、结果和经验均归该实验目录。
变更模型或任务范围时使用新目录，避免混合实验身份。环境变量优先级保持原版规则。

```text
python <entrypoint> status
python <entrypoint> --workspace <experiment-dir> demo -- --k 2
python <entrypoint> --workspace <experiment-dir> setup -- lab --dry-run
python <entrypoint> --workspace <experiment-dir> setup -- lab
python <entrypoint> --workspace <experiment-dir> check -- --bench lab
python <entrypoint> --workspace <experiment-dir> run -- --bench lab --only-domains antitrust-competition --max-tasks 1 --k 1 --mode parallel --dry-run
python <entrypoint> --workspace <experiment-dir> experiment -- --bench lab --only-domains antitrust-competition --max-tasks 1 --k 1 --mode parallel
```

`experiment` 按顺序运行原版 run、judge、report，同步 bench/subset/substrate/k/mode/seed；
任一步失败立即返回其退出码。`--dry-run` 只预览 run，不调用 judge/report。三个动作仍可分别执行，
单步命令的上游参数原样传递。`experiment` 要求完整参数名，不接受 `--dry`、`--ben` 等缩写，
以免后续阶段丢失预览状态或实验身份。路由 `preview_only=true` 时必须传 `--dry-run`。
`bridge` 仅在用户明确要求启动 API bridge 时单独调用，不随实验自动常驻。
真实运行和评分会调用模型并产生费用；请求仅检查、预览或 Demo 时不得升级为真实实验。

## 平台和验证

原版运行要求 Linux 与 Python 3.12/3.13。Windows 的 `auto` 使用 WSL；可显式指定
`--runtime wsl --wsl-distro Ubuntu-24.04`。发行版缺失或默认发行版不可用时，选择已安装可用发行版，
不安装系统或修改 WSL 默认设置。WSL 使用 Linux 内的模型配置、凭据、Node、uv、gcloud、Docker 等依赖；
Windows 环境变量和凭据不会由工具隐式导出到 Linux。可用 `--python` 指定对应运行环境中的解释器。

`status` 仅证明快照完整性；`--plan` 仅证明命令可构造；Demo 不使用真实模型。
`status` 同时报告校验覆盖：Windows 和未启用 POSIX metadata 的 WSL Windows 挂载无法核验
实际执行位，但仍核验完整字节、Git blob/tree 和提交内的模式元数据；原生 POSIX 执行位继续严格检查。
正式实验以实际退出码、summary、deliverables、judged/report 为证据。缺少数据、依赖、凭据、
模型权限或实际评分时保留 partial/unverified，不将 Demo 成功当成基准提升已复现。
原版执行器网络不受限，Codex executor 关闭 sandbox；正式复现实验需按上游实验文档配置隔离环境
与防止获取公开答案的网络限制。
