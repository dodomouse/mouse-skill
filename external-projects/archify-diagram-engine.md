# Archify 固定版本与迁移关系

Archify 是固定外部能力提供方（Provider，即由内部 Diagram Designer 调用的图形校验与交付引擎）。完整身份、安装边界和更新流程见 [Provider 说明](providers/archify.md)。

## 当前固定版本

- 上游项目：[tt-a1i/archify](https://github.com/tt-a1i/archify)
- 正式标签：`v3.2.0`
- 固定提交：`208acba8d412335185b2056fedf54b3405df43fb`
- Git 树：`7f87451866bb04eb0fadcac4c67bdc5cf351bd73`
- 软件包版本：`3.2.0`
- 运行要求：Node.js 18 或更高版本
- 许可证：MIT License（MIT 开源许可证）
- 现有快照：`3rd-project/archify`
- 完整性清单：`3rd-project/archify.upstream.json`

现有快照包含 1,170 个文件、149 个目录和 102,284,146 字节，不包含上游 `.git` 元数据。它完整保留上游源码，用于网络安装、离线缓存、旧安装兼容与回退校验；不能逐文件打本地补丁，也不把其中的 `SKILL.md` 注册为公开 Skill。

## 统一解析与安装

标准安装从 active lock 指定的 GitHub 提交归档准备 Archify，在事务临时目录核对归档摘要、文件集合、路径、链接、包版本和命令入口。五个必需 Provider 全部通过 doctor、smoke 和适配器握手后，安装器才认领 Provider bundle，随后才安装当前注册的公开 Skills。

运行时由 Provider Hub（内部 Provider 解析和执行库）读取 `provider-runtime.json` 并核对受管入口。至少一个兼容周期内继续识别 `.wuyong-third-party/archify`，但仅在入口和清单身份一致时使用；半安装、清单缺失或身份不符时报告不可用，不搜索 `PATH` 中的其他 Archify。

`run_bundled_archify.py`、`install_archify_companion.py` 等旧入口保留为兼容入口，并委托统一 Provider 实现，不维护第二套安装或解析状态。

## 边界与限制

- Archify 不是公开 Skill；Provider 品牌不进入公开 Skill Registry。
- Archify 只接收 Code Map、Business Map、Architecture 或 Review delta 的可信投影。
- 命令成功只说明对应图形操作完成，不证明图中事实、代码安全性或整个任务已经验证。
- `visual-check` 需要 Chrome 或 Chromium；缺少浏览器时必须报告未验证。
- CLI 的图形交付格式为 HTML，页面内嵌 SVG；SVG、PNG 等独立文件由页面导出功能生成，浏览器导出应单独验证。
- 3.2.0 的默认交付更新检查必须通过 `ARCHIFY_UPDATE_CHECK_DISABLED=1` 关闭；受管运行保持离线，不写上游更新缓存。
- 不执行 `npx skills add`、`npx skills use`、上游 Skill 安装、自更新或全局 npm 安装。
- 普通任务不联网安装或升级；只读上游检查不会修改 active lock。
