# Wuyong Skill Map

本文件记录 repo-managed `wuyong-*` discoverable skills、`wuyong-task-wizard` internal modules 和内部 route template map。

- `source_of_truth: wuyong-skill-versions.md`
- `source_of_truth: wuyong-task-wizard/internal-modules/registry.json`
- `route_source_of_truth: wuyong-task-wizard/references/routing-matrix.md`

这是人工维护的同步视图。修改 discoverable skill registry、internal module registry 或 task-wizard routing matrix 后，必须运行 `python3 scripts/run_skill_map_consistency_selftest.py`。

## Current Shape

- Codex 可发现、可安装的 repo-managed skill：8 个。
- Wizard 内部能力保留在 `wuyong-task-wizard/internal-modules/` 下，使用 `MODULE.md`，不作为可安装 skill 暴露。
- 唯一公开任务执行入口：`wuyong-task-wizard`。三个显式 modifier 是 `wuyong-workflow-runtime`、`wuyong-habit-ultra`、`wuyong-loop-task`；direct calls 都归一化到 wizard lifecycle。
- native Codex Direct Execution 是普通 route 默认；workflow 仅显式/长任务/恢复时进入 Managed Workflow。Superpowers 是显式可选 provider。canonical habit 是唯一 profile authority；Ultra target 固定 8、effective 0..8。optimize-test、check-version、code-map、business-map 是按需领域/执行支持能力，不新增 lifecycle。
- `wuyong-runtime-foundation` 已迁入内部 module，不作为可安装 skill 暴露。
- 内部支撑能力由 wizard 按 route / phase 懒加载。

## Discoverable Skill Inventory

| Skill | Version | Function |
| --- | --- | --- |
| `wuyong-task-wizard` | `2.33` | 唯一公开 facade：native-first Instruction Analysis、Direct/Managed lifecycle、风险驱动 Policy、事件驱动 slot refill 与 Verification Gate。 |
| `wuyong-habit-ultra` | `0.9` | 公开 Ultra modifier；canonical profile、target 8、effective 0..8、宿主证据 Full Load Gate、Downshift 与任一终态立即补位。 |
| `wuyong-code-map` | `0.9` | 确定性代码图谱、影响查询、evidence provenance 与置信度治理。 |
| `wuyong-business-map` | `0.4` | source/claim/ontology/graph/验证缺口治理。 |
| `wuyong-workflow-runtime` | `1.5` | 显式/复杂任务的 Managed Workflow modifier；输出 event-driven host refill contract，Verification Gate 保持完成权限。 |
| `wuyong-optimize-test` | `0.2` | 固定 `<IMPLEMENTATION_ROOT>/test` 的 Test Co-change Gate。 |
| `wuyong-loop-task` | `0.3` | 归一化到 wizard 的 explicit bounded-loop 兼容 modifier。 |
| `wuyong-check-version` | `0.2` | 无 habit 的只读 equal/ahead/behind/diverged 版本审计。 |

## Internal Module Inventory

内部 module 由 `wuyong-task-wizard` 通过 `scripts/internal_module_loader.py` 按 route / phase 选择；它们不能出现在 Codex discoverable skill inventory 中，也不要求用户直接记忆或选择。

| Module | Version | Role | Entry |
| --- | --- | --- | --- |
| wuyong-bugfix-discipline | 0.5 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-bugfix-discipline/MODULE.md` |
| wuyong-change-impact-reviewer | 0.3 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-change-impact-reviewer/MODULE.md` |
| wuyong-chrome-access | 0.2 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-chrome-access/MODULE.md` |
| wuyong-ci-adapter | 0.2 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-ci-adapter/MODULE.md` |
| wuyong-closeout-sync | 0.7 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-closeout-sync/MODULE.md` |
| wuyong-codereview | 0.5 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-codereview/MODULE.md` |
| wuyong-context-budgeter | 0.4 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-context-budgeter/MODULE.md` |
| wuyong-correction-memory | 0.5 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-correction-memory/MODULE.md` |
| wuyong-diagnose-loop | 0.6 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-diagnose-loop/MODULE.md` |
| wuyong-diagram-designer | 0.1 | communication-artifact | `wuyong-task-wizard/internal-modules/wuyong-diagram-designer/MODULE.md` |
| wuyong-environment-doctor | 0.2 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-environment-doctor/MODULE.md` |
| wuyong-evidence-guardian | 0.8 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-evidence-guardian/MODULE.md` |
| wuyong-external-reference-intake | 0.2 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-external-reference-intake/MODULE.md` |
| wuyong-external-capability-adapter | 0.3 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-external-capability-adapter/MODULE.md` |
| wuyong-frontend-business-map | 0.3 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/MODULE.md` |
| wuyong-habit | 1.5 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-habit/MODULE.md` |
| wuyong-habit-full | 2.8 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-habit-full/MODULE.md` |
| wuyong-habit-lite | 2.4 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-habit-lite/MODULE.md` |
| wuyong-hmex-intake | 0.5 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-hmex-intake/MODULE.md` |
| wuyong-interface-designer | 0.5 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-interface-designer/MODULE.md` |
| wuyong-knowledge-distiller | 0.3 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-knowledge-distiller/MODULE.md` |
| wuyong-knowledge-router | 0.6 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-knowledge-router/MODULE.md` |
| wuyong-operation-guardrails | 0.5 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-operation-guardrails/MODULE.md` |
| wuyong-policy-enforcer | 0.5 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/MODULE.md` |
| wuyong-runtime-execution | 0.1 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-runtime-execution/MODULE.md` |
| wuyong-runtime-foundation | 0.2 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/MODULE.md` |
| wuyong-runtime-trace | 0.4 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-runtime-trace/MODULE.md` |
| wuyong-skill-auditor | 1.10 | audit | `wuyong-task-wizard/internal-modules/wuyong-skill-auditor/MODULE.md` |
| wuyong-slice-contract | 0.2 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-slice-contract/MODULE.md` |
| wuyong-task-context | 0.15 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-task-context/MODULE.md` |
| wuyong-task-playdown | 5.9 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-task-playdown/MODULE.md` |
| wuyong-tdd-slice | 0.6 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-tdd-slice/MODULE.md` |
| wuyong-testcase-normalizer | 0.5 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-testcase-normalizer/MODULE.md` |
| wuyong-verification-orchestrator | 0.5 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-verification-orchestrator/MODULE.md` |
| wuyong-vertical-slice-planner | 0.6 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-vertical-slice-planner/MODULE.md` |

## Internal Route Template Map

| Internal route template | Trigger signal | Module loading rule |
| --- | --- | --- |
| healthcheck | repository healthcheck、install check、registry validation 或 selftest request | `internal_module_loader.py route healthcheck` |
| bugfix | defect、failure、regression、test red 或明确修复请求 | `internal_module_loader.py route bugfix` |
| code-analysis | code map、impact analysis、review、architecture / dependency scan、security-sensitive inspection | `internal_module_loader.py route code-analysis` |
| small-task | bounded implementation、documentation update、small refactor 或 local cleanup | `internal_module_loader.py route small-task` |
| large-playdown | long-running objective、multi-slice implementation、broad migration 或 resumable Managed Workflow | `internal_module_loader.py route large-playdown` |
| takeover | 6 位任务编号恢复、existing Codex handoff、missing context reconstruction 或 resume preflight | `internal_module_loader.py route takeover` |
| execution.runtime | explicit runtime execution intent 或 workflow-runtime 已物化 `work_unit` | `internal_module_loader.py route execution.runtime` |
| execution.test-cochange | behavior code/test co-change gate 或 publish 前测试映射检查 | `internal_module_loader.py route execution.test-cochange` |

## Install Rule

根安装脚本只安装 `wuyong-skill-versions.md` 注册的 discoverable skills。内部 modules 由 `wuyong-task-wizard` 懒加载，不进入用户可见 skill 列表。

## Safety Rules

- 默认不 commit、不 push、不 force push。
- 普通 repo-scoped 工程写入使用隐式 allow Policy Decision；只有高风险边界向用户展示 `needs_user_decision|block`。
- 完成声明前必须经过 Verification Gate；有 diff 时必须经过 Change Impact Review。
- 直接 `$wuyong-xxx` 的旧式调用必须通过 `internal-modules/legacy-invocation-map.json` 回到 wizard 路由。
