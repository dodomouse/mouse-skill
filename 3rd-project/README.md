# 第三方工程

本目录保存随 mouse-skill 一起分发、但保持独立边界的第三方工程源码。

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
