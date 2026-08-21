# External Projects

`external-projects/` 只保存不作为本仓可安装 Skill 路由的外部项目元数据、采用关系和更新策略。

本目录本身不保存第三方源码或可安装 Skill。互联网第三方 Skill 仍按 [EXTERNAL_SKILLS.md](../EXTERNAL_SKILLS.md) 管理；非 Skill 的上游项目通常只在这里记录采用边界和更新入口。经用户明确授权的 Archify 是例外：完整工作树位于 `3rd-project/archify`，本目录只保存它与 mouse-skill 的集成说明；Archify 上游 `SKILL.md` 不会注册为公开 Skill。

使用规则：

- 只写项目说明、registry、upstream audit 链接和本地集成关系。
- 默认不复制第三方仓库、包管理文件、源码目录或构建产物；已批准例外必须固定提交、保留许可证并提供完整性校验与独立更新入口。
- 更新本地规则前，先更新对应 `upstream-audits/` 文档。
- 如需引入第三方源码，必须先走仓库治理审批、许可证归因和 no-vendor 例外说明。
- `related_local_skills` 只能引用当前 public Skill 或已注册 internal Module；兼容 alias 和退休名称不得作为当前 owner。
- 有真实 upstream audit 时使用 `upstream_audit`；只有 pinned provider provenance 时使用
  `provenance_registry` + `provenance_provider_id`，不得把无关历史文件标成当前审计。

引用完整性检查：

```bash
python3 external-projects/validate_registry.py
```
