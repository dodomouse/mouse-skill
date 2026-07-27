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
      "description": "唯一公开任务入口：面向 GPT-5.6 Sol+ 完成指令分析、Session 化写入授权、内容绑定用户决策、完整 Diff 范围审计与证据 Verification Gate。",
      "name": "wuyong-task-wizard",
      "path": "wuyong-task-wizard",
      "version": "3.5"
    },
    {
      "description": "唯一公开工程任务恢复别名：只读校验当前项目 canonical snapshot，并归一化回 task-wizard resume/preflight 生命周期。",
      "name": "wuyong-task-resume",
      "path": "wuyong-task-resume",
      "version": "0.1"
    },
    {
      "description": "公开 Ultra 兼容 modifier：映射到 canonical wuyong-habit + profile=ultra，只表达 parallel-independent preference。",
      "name": "wuyong-habit-ultra",
      "path": "wuyong-habit-ultra",
      "version": "1.1"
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
      "description": "Managed Workflow admission 后的可选持久化、单快照 Resume 与有界恢复设施；Direct Execution 保持零持久化。",
      "name": "wuyong-workflow-runtime",
      "path": "wuyong-workflow-runtime",
      "version": "2.3"
    },
    {
      "description": "公开 bounded-loop 兼容 modifier：经 task-wizard 归一化；普通 final-goal 自动恢复由 workflow runtime v2 掌权。",
      "name": "wuyong-loop-task",
      "path": "wuyong-loop-task",
      "version": "0.3"
    },
    {
      "description": "只读检查外置 skill / 能力包与上游 Git 的 equal、ahead、behind、diverged 关系；只给建议，不自动升级。",
      "name": "wuyong-check-version",
      "path": "wuyong-check-version",
      "version": "0.2"
    }
  ],
  "updated_at": "2026-07-27"
}
```
