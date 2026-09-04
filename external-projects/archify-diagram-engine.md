# Archify 固定版本与迁移关系

Archify 是固定外部能力提供方（Provider，即由内部 Diagram Designer 调用的图形校验与交付引擎）。完整身份、安装边界和更新流程见 [Provider 说明](providers/archify.md)。

## 当前固定版本

- 上游项目：[tt-a1i/archify](https://github.com/tt-a1i/archify)
- 固定提交：`98648ce928d2bda5516ec85b699e0b1ae8530885`
- Git 树：`3d189e19a6a80c310fe21341cd21ab95b2ca4c76`
- 软件包版本：`2.15.0`
- 运行要求：Node.js 18 或更高版本
- 许可证：MIT License（MIT 开源许可证）
- 现有快照：`3rd-project/archify`
- 完整性清单：`3rd-project/archify.upstream.json`

现有快照包含 432 个文件、54 个目录和 36,328,224 字节，不包含上游 `.git` 元数据。它暂时保留，用于网络安装、离线缓存、旧安装兼容和回退完成前的安全迁移；不能逐文件打本地补丁，也不把其中的 `SKILL.md` 注册为公开 Skill。

## 统一解析与安装

标准安装从 active lock 指定的 GitHub 提交归档准备 Archify，在事务临时目录核对归档摘要、文件集合、路径、链接、包版本和命令入口。四个必需 Provider 全部通过 doctor、smoke 和适配器握手后，安装器才认领 Provider bundle，随后才安装 8 个公开 Skills。

运行时由 Provider Hub（内部 Provider 解析和执行库）读取 `provider-runtime.json` 并核对受管入口。至少一个兼容周期内继续识别 `.wuyong-third-party/archify`，但仅在入口和清单身份一致时使用；半安装、清单缺失或身份不符时报告不可用，不搜索 `PATH` 中的其他 Archify。

`run_bundled_archify.py`、`install_archify_companion.py` 等旧入口保留为兼容入口，并委托统一 Provider 实现，不维护第二套安装或解析状态。

## 边界与限制

- Archify 不是公开 Skill；Provider 品牌不进入公开 Skill Registry。
- Archify 只接收 Code Map、Business Map、Architecture 或 Review delta 的可信投影。
- 命令成功只说明对应图形操作完成，不证明图中事实、代码安全性或整个任务已经验证。
- `visual-check` 需要 Chrome 或 Chromium；缺少浏览器时必须报告未验证。
- 不执行 `npx skills add`、`npx skills use`、上游 Skill 安装、自更新或全局 npm 安装。
- 普通任务不联网安装或升级；只读上游检查不会修改 active lock。
