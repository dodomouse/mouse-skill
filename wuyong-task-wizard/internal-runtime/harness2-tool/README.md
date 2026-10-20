# Harness² 独立实验工具

该目录是可独立复制的标准库 CLI 适配器。完整上游源码位于仓库
`3rd-project/harness2/`，来源身份与全树校验由相邻 `harness2.upstream.json` 保存。
不修改上游算法，不把实验结果用于改写 Wizard。

```text
python scripts/harness2_tool.py status
python scripts/harness2_tool.py --target-root <new-tool-directory> install
python <new-tool-directory>/harness2_tool.py --workspace <experiment-directory> demo -- --k 2
```

Windows 使用已安装的 Linux WSL，例如在动作前增加
`--runtime wsl --wsl-distro Ubuntu-24.04`；原生 Linux 可用 `--python python3.12`。
模型实验、安装依赖、评分与报告的命令见
[`harness2-experiments.md`](../../references/harness2-experiments.md)。

源码快照和实验工作区分离：工具在工作区以原版 wheel 布局放置未修改的 Python 包和第三方运行器，
使原版配置自然读取工作区 `.env`、`dependencies/` 与 `runs/`。原版脚本、基准、执行器、
候选组合、经验库、评分规则和参数仍由上游 CLI 持有。启动前核对源码及已部署代码；
已有同名非托管目录或被修改的代码拒绝覆盖。安装只写用户指定的新独立目录，不修改全局 Python 或 PATH。

独立安装包含完整快照、入口、校验器与回执。普通 Wizard copy 安装只包含适配器，
需指定 `HARNESS2_TOOL_ROOT`；完整工具不进入五个代码智能 Provider 的必需安装事务。

最低验证：

```text
python scripts/update_harness2_snapshot.py verify
python -B wuyong-task-wizard/internal-runtime/harness2-tool/snapshot_selftest.py
python -B wuyong-task-wizard/internal-runtime/harness2-tool/selftest.py
```

本地 Demo 应在 Linux Python 3.12/3.13 下另外实际运行，确认两个账目任务及两种模式成功。
测试命令成功证明相关合同；Demo 成功不证明模型性能、在线模型可用性或三个基准已复现。
