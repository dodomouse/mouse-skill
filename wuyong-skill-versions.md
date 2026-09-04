# Wuyong Skill Versions

Machine-readable source of truth for repo-managed public/installable `wuyong-*` skills. User/model invocation semantics are owned by each `skill.capability.json`; internal route modules are registered separately and are never public inventory.

`installable_skill_count` 是当前语义字段；`discoverable_skill_count` 仅作为旧受保护校验器的兼容别名并必须与其相等，不表示模型可发现性。

```json
{
  "discoverable_skill_count": 7,
  "installable_skill_count": 7,
  "internal_module_registry": "wuyong-task-wizard/internal-modules/registry.json",
  "public_entry": "wuyong-task-wizard",
  "registry_scope": "public_installable_skills",
  "schema_version": "2.0",
  "skills": [
    {
      "description": "吴勇工程任务的唯一公开入口；为强 Agent 模型提供指令分析、风险授权、按需运行时准入、确定性验证和结果报告，不规定模型如何思考或实施。",
      "name": "wuyong-task-wizard",
      "path": "wuyong-task-wizard",
      "version": "4.23.1"
    },
    {
      "description": "当前工程项目恢复别名；只读校验 canonical snapshot，并归一化回 Wizard preflight。",
      "name": "wuyong-task-resume",
      "path": "wuyong-task-resume",
      "version": "0.5"
    },
    {
      "description": "确定性代码地图：建立跨层影响、业务行为、架构依赖、测试覆盖候选与可追溯运行结果，并审查静态图谱。",
      "name": "wuyong-code-map",
      "path": "wuyong-code-map",
      "version": "1.7.0"
    },
    {
      "description": "软件架构智能：治理领域、限界上下文、模块边界、依赖规则、架构评审、ADR 与渐进式重构，并维护可验证 Architecture Map。",
      "name": "wuyong-architecture",
      "path": "wuyong-architecture",
      "version": "0.2.0"
    },
    {
      "description": "业务知识治理：建设、维护、晋升和投影可追溯的项目 Business Map。",
      "name": "wuyong-business-map",
      "path": "wuyong-business-map",
      "version": "1.4.2"
    },
    {
      "description": "基于既有 Business Map 联网研究外部领域知识，生成离线 HTML Knowledge Site 与业务复核材料。",
      "name": "wuyong-business-knowledge",
      "path": "wuyong-business-knowledge",
      "version": "1.3.1"
    },
    {
      "description": "显式或复杂任务使用的 Managed Workflow modifier；按需生成 active-slice runtime contract，不接管普通 Direct Execution。",
      "name": "wuyong-workflow-runtime",
      "path": "wuyong-workflow-runtime",
      "version": "3.7.2"
    }
  ],
  "updated_at": "2026-09-04"
}
```
