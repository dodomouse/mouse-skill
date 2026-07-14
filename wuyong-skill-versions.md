# Wuyong Skill Versions

Machine-readable registry for repo-managed Codex-discoverable `wuyong-*` skills. Internal modules are registered under `wuyong-task-wizard/internal-modules/registry.json` and are not listed here as installable Skills.

```json
{
  "discoverable_skill_count": 8,
  "internal_module_registry": "wuyong-task-wizard/internal-modules/registry.json",
  "public_entry": "wuyong-task-wizard",
  "registry_scope": "discoverable_skills_only",
  "schema_version": "2.0",
  "skills": [
    {
      "description": "唯一公开任务入口：无菜单完成指令分析、策略/路径边界、恢复承接、workflow admission、delegation handoff 与 Verification Gate。",
      "name": "wuyong-task-wizard",
      "path": "wuyong-task-wizard",
      "version": "2.29"
    },
    {
      "description": "公开 Ultra modifier：映射到 canonical wuyong-habit + profile=ultra，固定声明 target 8、effective 0..8、Downshift 与持续补位。",
      "name": "wuyong-habit-ultra",
      "path": "wuyong-habit-ultra",
      "version": "0.7"
    },
    {
      "description": "确定性代码地图：建立跨层影响、业务行为、架构依赖、测试覆盖候选与 evidence provenance，并审查静态图谱。",
      "name": "wuyong-code-map",
      "path": "wuyong-code-map",
      "version": "0.9"
    },
    {
      "description": "业务知识治理：维护 source registry、claim-source、ontology、graph、验证缺口与可追溯文档，默认检索公开资料。",
      "name": "wuyong-business-map",
      "path": "wuyong-business-map",
      "version": "0.4"
    },
    {
      "description": "Wizard 强制使用的 workflow admission/state/evidence engine；显式调用作为 modifier，按需生成 active-slice runtime contract。",
      "name": "wuyong-workflow-runtime",
      "path": "wuyong-workflow-runtime",
      "version": "1.3"
    },
    {
      "description": "Test Co-change Gate：固定使用 <IMPLEMENTATION_ROOT>/test，映射行为改动与测试变更，并以真实验证或用户 waiver 收口。",
      "name": "wuyong-optimize-test",
      "path": "wuyong-optimize-test",
      "version": "0.2"
    },
    {
      "description": "公开 bounded-loop modifier：经 task-wizard 归一化，生成有界 loop contract，并由 workflow runtime、人工检查点与 Verification Gate 受控推进。",
      "name": "wuyong-loop-task",
      "path": "wuyong-loop-task",
      "version": "0.2"
    },
    {
      "description": "只读检查外置 skill / 能力包与上游 Git 的 equal、ahead、behind、diverged 关系；只给建议，不自动升级。",
      "name": "wuyong-check-version",
      "path": "wuyong-check-version",
      "version": "0.2"
    }
  ],
  "updated_at": "2026-07-13"
}
```
