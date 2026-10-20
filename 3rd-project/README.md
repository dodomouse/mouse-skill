# 第三方工程

本目录保存随 mouse-skill 一起分发、但保持独立边界的第三方工程源码。

## Harness²

`harness2/` 是用户指定本地工程 `google-research/harness2` 的完整固定 Git 工作树快照，
提交为 `1cfe254e8d25b15f37048c3730134686abe60335`，Git 树为
`edc756a4d03a2826a248115482084a176e60e751`。114 个跟踪文件原样保留，包括文档、Demo、
三个基准运行器及各许可证；不带 `.git`、凭据、下载数据、实验结果或本地 Wizard 归档。
项目主体为 Apache-2.0，第三方代码保留各自许可证。

独立入口 `python scripts/harness2_tool.py` 保留原版 setup/check/run/judge/report/demo/bridge，
以及顺序执行 run → judge → report 的 `experiment`。适配只发生在快照外；
`harness2.upstream.json` 绑定完整提交、树和每个文件的字节身份。

```text
python scripts/update_harness2_snapshot.py verify
python scripts/harness2_tool.py status
python scripts/harness2_tool.py --target-root <new-independent-tool-directory> install
```

本地来源同步使用 `update_harness2_snapshot.py sync --source-repo <repo> --revision <full-commit>`。
当前只支持首次导出和核验后的同提交 no-op；升级已有快照会明确拒绝覆盖，须另行审查迁移。
工具要求 Linux Python 3.12/3.13，Windows 可显式选定已安装 WSL 发行版。
完整工具独立安装，不加入五个代码智能 Provider 的必需事务，也不成为新公开 Skill。
普通 Wizard copy 安装不携带此快照，需配置 `HARNESS2_TOOL_ROOT`。

## Archify

`archify/` 是 [tt-a1i/archify](https://github.com/tt-a1i/archify) 的完整 Git 工作树快照（不含 `.git` 元数据）。当前固定到：

- 提交：`98648ce928d2bda5516ec85b699e0b1ae8530885`
- Git 树：`3d189e19a6a80c310fe21341cd21ab95b2ca4c76`
- 软件包版本：`2.15.0`
- 运行要求：Node.js 18 或更高版本
- 许可证：MIT License（MIT 开源许可证）；上游许可证原文保留在快照中

mouse-skill 的适配代码不修改 Archify 内部实现，只通过它公开的命令行接口运行。`archify.upstream.json` 记录完整文件清单，更新和安装时会逐文件核对。

检查当前快照：

```powershell
py -3 scripts\update_archify_snapshot.py verify --format json
```

检查上游 `main` 是否有新提交：

```powershell
py -3 scripts\update_archify_snapshot.py check-upstream --ref main --format json
```

更新时建议先审查目标提交，再使用完整提交号同步：

```powershell
py -3 scripts\update_archify_snapshot.py sync --ref <40位提交号> --format json
```

同步程序通过 GitHub 提交归档更新完整工作树，不会创建嵌套仓库、分支或 Git 引用。若当前快照已有本地修改，更新会停止；只有明确接受覆盖这些修改时才使用 `--force`。

安装 Wizard 时，Archify 会跟随实际 Skill 根安装到隐藏目录 `.wuyong-third-party/archify`。链接模式不可用时会安全回退为完整复制；Archify 不会成为新的公开 Skill。
