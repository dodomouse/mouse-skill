# 上游来源与升级

原作者：mzopedia。来源：[simplified-technical-chinese](https://github.com/mzopedia/simplified-technical-chinese)。
规范与词表采用 [CC BY 4.0](../scripts/vendor/LICENSE-CC-BY-4.0)，检查脚本与测试采用 [MIT](../scripts/vendor/LICENSE)。规范与词表在本 Skill 中保持原样，未做修改；本地 `SKILL.md`、适配器和安装自检为独立编写，不是上游 Skill 改名。使用与分发时保留作者、来源及两份许可证。

完整源码固定在 `3rd-project/simplified-technical-chinese/`；完整提交身份、文件模式、Git blob、SHA-256 和版本以 `3rd-project/simplified-technical-chinese.upstream.json` 为准。首次吸收为上游 0.2，提交 `90ad0f004b26d7a66e286980b5efaf4769ad8584`。后续升级以 manifest 为事实源。

独立安装仅携带本地 Skill，以及非发现目录 `scripts/vendor/` 中的原始检查器、规范、词表、测试、示例和许可证。每个 vendor 文件与完整源码快照逐字节一致。上游 `SKILL.md` 仅保存在隐藏快照中，不进入本地公开安装和路由。运行时不依赖源 checkout，不下载代码，也不安装上游 Skill。

在 mouse-skill 仓库根目录运行：

```bash
python3 scripts/update_stc_snapshot.py verify
python3 scripts/update_stc_snapshot.py check --source /path/to/simplified-technical-chinese --ref HEAD
python3 scripts/update_stc_snapshot.py sync --source /path/to/simplified-technical-chinese --ref <full-commit>
python3 wuyong-simplified-technical-chinese/scripts/selftest.py
python3 -B -m unittest discover -s wuyong-simplified-technical-chinese/scripts/vendor/tests
```

`check` 只比较本地 Git 对象，不 fetch、不联网。`sync` 导出指定提交的完整树并同步分发文件，源 checkout 中未提交和未跟踪的内容不进入快照，源目录保持只读。快照或 vendor 存在本地改动时停止，不覆盖修改；升级失败按原始错误处理，不把部分同步当作成功。

同一仓库的同步操作通过 `.stc-sync.lock` 目录锁互斥。进程被强制终止后，维护者先核对运行进程、正式目录与 `.stc-sync-*` 备份，再手动恢复遗留锁或备份；脚本不自动清理这些待核对内容。

升级后核对 Python 版本、CLI 参数、诊断级别和本地保真约束，运行上游测试、本地自检及仓库正式检查，再同步本地 VERSION、版本 registry 和 capability 派生索引。不要用 `npx skills update` 覆盖本地入口。

安装支持 `scripts/install.sh`（macOS / Linux）和 `scripts/install.ps1`（Windows）的 `--scope user|codex-home|repo`、`--link|--copy`。`user` 默认目录为 `$HOME/.agents/skills`，可用 `AISKILL_SKILLS_ROOT` 指定；`repo` 仅提示如何加载当前目录。仅在用户请求安装时执行安装动作。复制安装包含所有运行材料，不要求同时复制 `3rd-project/`。
