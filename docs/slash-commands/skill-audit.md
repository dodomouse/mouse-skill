---
summary: "运行 skill 工程化校验、描述路由审计和缺口检查。"
read_when:
  - "新增或修改 wuyong skill"
  - "审计 skill 描述和工程结构"
---

# /skill-audit

目标：检查 skill 是否是可校验工程单元，而不是只有 Markdown。

执行：

```bash
python3 scripts/validate_skills.py
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/docs_list.py --match skill
```

检查点：

- `SKILL.md` front matter 的 `name` / `description`
- description 是否过长或不适合路由
- `VERSION`、`skill.capability.json`、版本注册表是否一致
- 是否缺少 references / scripts / selftests
- 新增 capability metadata 是否需要同步
