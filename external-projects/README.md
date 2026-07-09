# External Projects

`external-projects/` 只保存非 skill 外部项目的元数据、采用关系和更新策略。

本目录不保存第三方源码、不保存 upstream checkout、不保存可安装 skill。互联网第三方 skill 仍按 [EXTERNAL_SKILLS.md](../EXTERNAL_SKILLS.md) 管理；非 skill 的上游项目，例如 TACO，只在这里记录采用边界和后续更新入口。

使用规则：

- 只写项目说明、registry、upstream audit 链接和本地集成关系。
- 不复制第三方仓库、包管理文件、源码目录或构建产物。
- 更新本地规则前，先更新对应 `upstream-audits/` 文档。
- 如需引入第三方源码，必须先走仓库治理审批、许可证归因和 no-vendor 例外说明。
