# External Projects

`external-projects/` 只保存不作为本仓可安装 Skill 路由的外部项目元数据、采用关系和更新策略。

本目录不保存第三方源码、不保存 upstream checkout、不保存可安装 skill。互联网第三方 skill 仍按 [EXTERNAL_SKILLS.md](../EXTERNAL_SKILLS.md) 管理；非 skill 的上游项目，例如 TACO，只在这里记录采用边界和后续更新入口。若上游仓库同时提供 `SKILL.md`，但本仓只把其公开 CLI/API 作为独立外部引擎使用，且不安装或路由该上游 Skill，也在这里记录 no-vendor 集成边界。

使用规则：

- 只写项目说明、registry、upstream audit 链接和本地集成关系。
- 不复制第三方仓库、包管理文件、源码目录或构建产物。
- 更新本地规则前，先更新对应 `upstream-audits/` 文档。
- 如需引入第三方源码，必须先走仓库治理审批、许可证归因和 no-vendor 例外说明。
- `related_local_skills` 只能引用当前 public Skill 或已注册 internal Module；兼容 alias 和退休名称不得作为当前 owner。
- 有真实 upstream audit 时使用 `upstream_audit`；只有 pinned provider provenance 时使用
  `provenance_registry` + `provenance_provider_id`，不得把无关历史文件标成当前审计。

引用完整性检查：

```bash
python3 external-projects/validate_registry.py
```
