# Wuyong Skill Versions

Machine-readable source of truth for repo-managed public/installable `wuyong-*` skills. User/model invocation semantics are owned by each `skill.capability.json`; internal route modules are registered separately and are never public inventory.

```json
{
  "discoverable_skill_count": 6,
  "internal_module_registry": "wuyong-task-wizard/internal-modules/registry.json",
  "public_entry": "wuyong-task-wizard",
  "registry_scope": "public_installable_skills",
  "schema_version": "2.0",
  "skills": [
    {
      "description": "吴勇工程任务的唯一公开入口；为强 Agent 模型提供指令分析、风险授权、按需运行时准入、确定性验证和结果报告，不规定模型如何思考或实施。",
      "name": "wuyong-task-wizard",
      "path": "wuyong-task-wizard",
      "version": "4.8"
    },
    {
      "description": "当前工程项目恢复别名；只读校验 canonical snapshot，并归一化回 Wizard preflight。",
      "name": "wuyong-task-resume",
      "path": "wuyong-task-resume",
      "version": "0.5"
    },
    {
      "description": "确定性代码地图：建立跨层影响、业务行为、架构依赖、测试覆盖候选与 evidence provenance，并审查静态图谱。",
      "name": "wuyong-code-map",
      "path": "wuyong-code-map",
      "version": "1.4"
    },
    {
      "description": "业务知识治理：维护 source registry、claim-source、ontology、graph、验证缺口与可追溯文档，默认检索公开资料。",
      "name": "wuyong-business-map",
      "path": "wuyong-business-map",
      "version": "0.9"
    },
    {
      "description": "基于既有 Business Map 联网研究外部领域知识，以 Source→Claim→Knowledge 证据链生成 Review Pack 与离线 HTML Knowledge Site。",
      "name": "wuyong-business-knowledge",
      "path": "wuyong-business-knowledge",
      "version": "1.2.0"
    },
    {
      "description": "显式或复杂任务使用的 Managed Workflow modifier；按需生成 active-slice runtime contract，不接管普通 Direct Execution。",
      "name": "wuyong-workflow-runtime",
      "path": "wuyong-workflow-runtime",
      "version": "3.5"
    }
  ],
  "updated_at": "2026-08-11"
}
```
