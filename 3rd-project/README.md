# 第三方工程

本目录保存随 mouse-skill 一起分发、但保持独立边界的第三方工程源码。

## Archify

`archify/` 是 [tt-a1i/archify](https://github.com/tt-a1i/archify) 的完整 Git 工作树快照（不含 `.git` 元数据）。当前固定到：

- 提交：`7e45f36c66de1254d5ad6ba1d878f6499ea269fd`
- Git 树：`960efa12926bbe4bba96855629d72240f1c3b5c4`
- 软件包版本：`3.2.0`
- 运行要求：Node.js 18 或更高版本
- 许可证：Apache-2.0；过渡前的贡献保留 MIT 授权。原文见快照中的 `LICENSE`、`LICENSE-MIT` 与 `NOTICE`

以上身份以 `archify.upstream.json` 为准；本页与清单不一致时以清单为准。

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

标准安装由 Provider Manager 按激活锁下载同一固定提交的归档，安装到实际 Skill 根下的隐藏目录 `.wuyong-third-party/archify`；本快照用于离线审计和兼容回归。Archify 不会成为新的公开 Skill。

## 其他快照

| 目录 | 上游 | 固定提交 | 版本 | 许可证 | 校验与更新 |
| --- | --- | --- | --- | --- | --- |
| `answer-me-with-html/` | [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html) | `edccab07c012e2141585f8ddb18a62e01664fa2b` | 0.5.11 | MIT | `scripts/update_answer_html_snapshot.py` |
| `simplified-technical-chinese/` | [mzopedia/simplified-technical-chinese](https://github.com/mzopedia/simplified-technical-chinese) | `90ad0f004b26d7a66e286980b5efaf4769ad8584` | 0.2 | 代码 MIT；规范与词表 CC-BY-4.0 | `scripts/update_stc_snapshot.py` |

两者的完整文件清单分别记录在同名 `.upstream.json` 中。
