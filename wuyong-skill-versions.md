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
      "description": "唯一公开任务入口：无菜单接收任务指令或用 6 位任务编号恢复，先完整分析、拆分并发/串行任务，并由 workflow runtime、内置 habit、playdown 和 verification gate 控制执行。",
      "name": "wuyong-task-wizard",
      "path": "wuyong-task-wizard",
      "version": "2.28"
    },
    {
      "description": "兼容入口：严格映射到 canonical wuyong-habit + profile=ultra，保留显式旧 skill 调用。",
      "name": "wuyong-habit-ultra",
      "path": "wuyong-habit-ultra",
      "version": "0.6"
    },
    {
      "description": "系统代码地图能力：建立跨层影响、业务行为、架构依赖、测试覆盖和运行证据链，并生成/审查静态图谱。",
      "name": "wuyong-code-map",
      "path": "wuyong-code-map",
      "version": "0.8"
    },
    {
      "description": "业务地图和业务知识图谱能力：默认允许联网检索公开资料，治理 source registry、claim-source、ontology、graph、验证缺口和文档生成。",
      "name": "wuyong-business-map",
      "path": "wuyong-business-map",
      "version": "0.3"
    },
    {
      "description": "动态工作流编排 facade：作为 wizard 可执行任务的全局控制层，在当前 active slice 内生成 Workflow Runtime Contract，并消费 runtime foundation 的 runner、spawn、cache 和 primitives。",
      "name": "wuyong-workflow-runtime",
      "path": "wuyong-workflow-runtime",
      "version": "1.2"
    },
    {
      "description": "测试共变更 Gate / Test Co-change Gate：为当前工程维护 test/ 目录、检查行为代码改动是否同步测试，并把验证证据登记到 test-manifest。",
      "name": "wuyong-optimize-test",
      "path": "wuyong-optimize-test",
      "version": "0.1"
    },
    {
      "description": "显式调用的 Loop Task 设计入口：把长期工程任务整理成发现、交付、验证、持久化、调度五步循环，并交由 workflow runtime / verifier / evidence gate 受控推进。",
      "name": "wuyong-loop-task",
      "path": "wuyong-loop-task",
      "version": "0.1"
    },
    {
      "description": "外置 skill / 能力包版本检查：检查 superpowers、cli-anything、ralph-codex 等第三方 skill 是否有上游更新，只提示升级建议，不自动升级。",
      "name": "wuyong-check-version",
      "path": "wuyong-check-version",
      "version": "0.1"
    }
  ],
  "updated_at": "2026-07-08"
}
```
