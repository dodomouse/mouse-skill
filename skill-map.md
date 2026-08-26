# Wuyong Skill Map

<!-- GENERATED PROJECTION: public and internal registries. Do not add field-level contracts here. -->

<!-- source_of_truth: wuyong-skill-versions.md -->
<!-- source_of_truth: wuyong-task-wizard/internal-modules/registry.json -->

事实源：

- public: `wuyong-skill-versions.md`
- internal: `wuyong-task-wizard/internal-modules/registry.json`
- execution entry: `wuyong-task-wizard/SKILL.md`

## Public/installable Skills (7)

| Skill | Purpose |
| --- | --- |
| `wuyong-task-wizard` | only public task lifecycle entry |
| `wuyong-task-resume` | read-only canonical project resume alias |
| `wuyong-code-map` | deterministic code graph and impact evidence |
| `wuyong-architecture` | domain boundaries, target dependencies, Architecture Map, ADR, and refactoring intelligence |
| `wuyong-business-map` | governed source/claim/business graph |
| `wuyong-business-knowledge` | Business Map-dependent external domain evidence, Review Pack, and offline Knowledge Site |
| `wuyong-workflow-runtime` | lazy Managed Workflow persistence/recovery runtime |

用户路径是 Wizard-first。这里列的是安装库存，不代表模型可发现性；后者由 capability Registry 的 `invocation.model_discoverable` 表达，`wuyong-task-resume` 是可安装、可由用户直接调用但不向模型自动发现的反例。

## Registered internal modules (8)

| Module | Load boundary |
| --- | --- |
| `wuyong-chrome-access` | explicit authorized Chrome/login-state access |
| `wuyong-diagram-designer` | explicit diagram render/validate/patch |
| `wuyong-policy-enforcer` | high-risk policy or publish boundary |
| `wuyong-verification-gate` | verification/high-risk review/publish |
| `wuyong-task-context` | admitted workflow or project resume |
| `wuyong-task-init` | explicit project initialization/refresh |
| `wuyong-artifact-provenance` | admitted managed artifact or explicit proposal |
| `wuyong-skill-maintenance` | explicit Skill/Registry/version audit |

所有普通 Direct route 加载 0 个 Module。Scope Lock、test-evidence、Foundation 与 Execution Adapter 是非注册内部 runtime/package。

## Legacy normalization

`wuyong-task-wizard/internal-modules/legacy-invocation-map.json` 是唯一机器源。旧 habit/loop/check-version 名称不对应目录、Registry entry 或安装目标。

一致性验证：

```bash
python3 scripts/run_skill_map_consistency_selftest.py
python3 scripts/validate_internal_modules.py
python3 scripts/wuyong_skill_versions.py verify
```
