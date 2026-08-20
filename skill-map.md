# Wuyong Skill Map

<!-- GENERATED PROJECTION: public and internal registries. Do not add field-level contracts here. -->

<!-- source_of_truth: wuyong-skill-versions.md -->
<!-- source_of_truth: wuyong-task-wizard/internal-modules/registry.json -->

事实源：

- public: `wuyong-skill-versions.md`
- internal: `wuyong-task-wizard/internal-modules/registry.json`
- execution entry: `wuyong-task-wizard/SKILL.md`

## Public discovery (6)

| Skill | Purpose |
| --- | --- |
| `wuyong-task-wizard` | only public task lifecycle entry |
| `wuyong-task-resume` | read-only canonical project resume alias |
| `wuyong-code-map` | deterministic code graph and impact evidence |
| `wuyong-business-map` | governed source/claim/business graph |
| `wuyong-business-knowledge` | Business Map-dependent external domain evidence, Review Pack, and offline Knowledge Site |
| `wuyong-workflow-runtime` | lazy Managed Workflow persistence/recovery runtime |

用户路径是 Wizard-first；Map/Knowledge/Workflow 的 discoverability 只保证独立领域触发可靠性。

## Registered internal modules (8)

| Module | Load boundary |
| --- | --- |
| `wuyong-chrome-access` | explicit authorized Chrome/login-state access |
| `wuyong-diagram-designer` | explicit diagram Capability/Facade/Adapter via independent Archify CLI; legacy renderer only by compatibility policy |
| `wuyong-policy-enforcer` | high-risk policy or publish boundary |
| `wuyong-verification-gate` | verification/high-risk review/publish |
| `wuyong-task-context` | admitted workflow or project resume |
| `wuyong-task-init` | explicit project initialization/refresh |
| `wuyong-artifact-provenance` | admitted managed artifact or explicit proposal |
| `wuyong-skill-maintenance` | explicit Skill/Registry/version audit |

所有普通非 diagram Direct route 加载 0 个 Module并执行 0 次 Archify probe。公开 Wizard 的
deterministic activation bridge 只在 diagram intent 命中后消费 route `optional_modules`，再从 internal
registry 解析现有 `wuyong-diagram-designer` facade；用户无需手工选择内部 Module。Diagram adapter
不注册为新 Module，也不依赖 Artifact Provenance。Scope Lock、test-evidence、Foundation 与
Execution Adapter 是非注册内部 runtime/package。

## Legacy normalization

`wuyong-task-wizard/internal-modules/legacy-invocation-map.json` 是唯一机器源。旧 habit/loop/check-version 名称不对应目录、Registry entry 或安装目标。

一致性验证：

```bash
python3 scripts/run_skill_map_consistency_selftest.py
python3 scripts/validate_internal_modules.py
python3 scripts/wuyong_skill_versions.py verify
```
