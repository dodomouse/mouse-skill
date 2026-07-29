# Wuyong Skill Map

本文件记录 repo-managed `wuyong-*` discoverable skills、`wuyong-task-wizard` internal modules 和内部 route template map。

- `source_of_truth: wuyong-skill-versions.md`
- `source_of_truth: wuyong-task-wizard/internal-modules/registry.json`
- `route_source_of_truth: wuyong-task-wizard/references/routing-matrix.md`

这是人工维护的同步视图。修改 discoverable skill registry、internal module registry 或 task-wizard routing matrix 后，必须运行 `python3 scripts/run_skill_map_consistency_selftest.py`。

## Current Shape

- Codex 可发现、可安装的 repo-managed skill：8 个。
- Wizard 内部 module：30 个。
- Wizard 内部能力保留在 `wuyong-task-wizard/internal-modules/` 下，使用 `MODULE.md`，不作为可安装 skill 暴露。
- 唯一公开任务执行入口：`wuyong-task-wizard`。唯一公开工程任务恢复别名是
  `wuyong-task-resume`；它只读恢复项目快照并归一化回现有 Wizard lifecycle，不建立第二套执行入口。
  三个显式 modifier 是 `wuyong-workflow-runtime`、`wuyong-habit-ultra`、`wuyong-loop-task`；
  direct calls 都归一化到 wizard lifecycle。
- Wizard 面向强 Agent 编码模型：`minimum_model_class: strong-agentic-coding-model`，优化目标为 `gpt-5.6-sol` 和 `stronger-successor-models`，弱模型兼容级别为 `best-effort`。
- Wizard 只承担 `Instruction Analysis`、`Risk Classification`、`Authorization Boundary`、`Optional Runtime Admission`、`Verification Gate` 和 `Final Reporting`。
- native Codex Direct Execution 是普通 route 默认，固定为零可见/持久化计划、零例行确认、零 runtime artifact；workflow 仅在显式、持久化恢复、长任务或真实独立 work unit 协调时进入 Optional Runtime Admission。
- Test Evidence 位于 `wuyong-task-wizard/internal-runtime/test-evidence/`，发现并复用项目原生测试结构，不作为 discoverable skill 或 internal module。
- Decision Gate 位于 `wuyong-task-wizard/internal-runtime/decision-gate/`，只在真正关键问题
  首次出现时懒加载；它不是 discoverable skill 或 internal module，用户交互上限与
  workflow iteration 分离。
- `wuyong-codereview` 内的 Task / Scope Compliance Review 与全局系统风险 Review 独立
  结论，检查 Acceptance、`out_of_scope`、Changed File 映射和同文件夹带修改。
- 只有无共享写状态且 Owned Paths 不冲突的独立 work unit 才能并发；无真实 subagent 能力时默认回退单 Agent 连续执行。
- `wuyong-runtime-foundation` 已迁入内部 module，不作为可安装 skill 暴露。
- 内部支撑能力由 wizard 按 route / phase 懒加载。

## Discoverable Skill Inventory

| Skill | Version | Function |
| --- | --- | --- |
| `wuyong-task-wizard` | `3.11` | 唯一公开 facade：canonical v4 snapshot 在 POSIX 与 Windows 都使用平台原生 fail-closed 安全存储，同时保留 Scope、Review 与 Verification Gate。 |
| `wuyong-task-resume` | `0.1` | 唯一公开工程任务恢复别名；只读恢复当前项目 canonical v4 快照并回到 Wizard resume/preflight。 |
| `wuyong-habit-ultra` | `1.1` | 公开 Ultra modifier；只在已物化独立 work unit 和真实宿主能力范围内请求并发，不制造任务凑数。 |
| `wuyong-code-map` | `0.9` | 确定性代码图谱、影响查询、evidence provenance 与置信度治理。 |
| `wuyong-business-map` | `0.4` | source/claim/ontology/graph/验证缺口治理。 |
| `wuyong-workflow-runtime` | `2.3` | 显式/复杂任务的 Managed Workflow modifier；Foundation assignment identity 端到端绑定，Verification Gate 保持完成权限。 |
| `wuyong-loop-task` | `0.3` | 归一化到 wizard 的 explicit bounded-loop 兼容 modifier。 |
| `wuyong-check-version` | `0.2` | 无 habit 的只读 equal/ahead/behind/diverged 版本审计。 |

## Internal Module Inventory

内部 module 由 `wuyong-task-wizard` 通过 `scripts/internal_module_loader.py` 按 route / phase 选择；它们不能出现在 Codex discoverable skill inventory 中，也不要求用户直接记忆或选择。

| Module | Version | Role | Entry |
| --- | --- | --- | --- |
| wuyong-chrome-access | 0.2 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-chrome-access/MODULE.md` |
| wuyong-ci-adapter | 0.2 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-ci-adapter/MODULE.md` |
| wuyong-closeout-sync | 0.7 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-closeout-sync/MODULE.md` |
| wuyong-codereview | 0.7 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-codereview/MODULE.md` |
| wuyong-context-budgeter | 0.4 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-context-budgeter/MODULE.md` |
| wuyong-correction-memory | 0.5 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-correction-memory/MODULE.md` |
| wuyong-diagram-designer | 0.1 | communication-artifact | `wuyong-task-wizard/internal-modules/wuyong-diagram-designer/MODULE.md` |
| wuyong-environment-doctor | 0.2 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-environment-doctor/MODULE.md` |
| wuyong-evidence-guardian | 0.8 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-evidence-guardian/MODULE.md` |
| wuyong-external-reference-intake | 0.2 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-external-reference-intake/MODULE.md` |
| wuyong-frontend-business-map | 0.3 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/MODULE.md` |
| wuyong-habit | 1.5 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-habit/MODULE.md` |
| wuyong-habit-full | 2.8 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-habit-full/MODULE.md` |
| wuyong-habit-lite | 2.4 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-habit-lite/MODULE.md` |
| wuyong-hmex-intake | 0.5 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-hmex-intake/MODULE.md` |
| wuyong-interface-designer | 0.5 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-interface-designer/MODULE.md` |
| wuyong-knowledge-distiller | 0.3 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-knowledge-distiller/MODULE.md` |
| wuyong-knowledge-router | 0.6 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-knowledge-router/MODULE.md` |
| wuyong-operation-guardrails | 0.5 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-operation-guardrails/MODULE.md` |
| wuyong-policy-enforcer | 0.9 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/MODULE.md` |
| wuyong-runtime-execution | 0.1 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-runtime-execution/MODULE.md` |
| wuyong-runtime-foundation | 0.8 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/MODULE.md` |
| wuyong-runtime-trace | 0.4 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-runtime-trace/MODULE.md` |
| wuyong-skill-auditor | 1.11 | audit | `wuyong-task-wizard/internal-modules/wuyong-skill-auditor/MODULE.md` |
| wuyong-slice-contract | 0.4 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-slice-contract/MODULE.md` |
| wuyong-task-context | 0.17 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-task-context/MODULE.md` |
| wuyong-task-init | 0.3 | project-initialization | `wuyong-task-wizard/internal-modules/wuyong-task-init/MODULE.md` |
| wuyong-task-playdown | 5.9 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-task-playdown/MODULE.md` |
| wuyong-testcase-normalizer | 0.5 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-testcase-normalizer/MODULE.md` |
| wuyong-vertical-slice-planner | 0.7 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-vertical-slice-planner/MODULE.md` |

## Internal Route Template Map

| Internal route template | Trigger signal | Module loading rule |
| --- | --- | --- |
| healthcheck | repository healthcheck、install check、registry validation 或 selftest request | `internal_module_loader.py route healthcheck` |
| bugfix | defect、failure、regression、test red 或明确修复请求 | `internal_module_loader.py route bugfix` |
| code-analysis | code map、impact analysis、review、architecture / dependency scan、security-sensitive inspection | `internal_module_loader.py route code-analysis` |
| small-task | bounded implementation、documentation update、small refactor 或 local cleanup | `internal_module_loader.py route small-task` |
| large-playdown | long-running objective、multi-slice implementation、broad migration 或 resumable Managed Workflow | `internal_module_loader.py route large-playdown` |
| takeover | 6 位任务编号恢复、existing Codex handoff、missing context reconstruction 或 resume preflight | `internal_module_loader.py route takeover` |
| project-init | 初始化、刷新或检查项目级 Agent 开发约束基线 | `internal_module_loader.py route project-init` |
| writing.factual | factual writing request | `internal_module_loader.py route writing.factual` |

## Install Rule

根安装脚本只安装 `wuyong-skill-versions.md` 注册的 discoverable skills。内部 modules 由 `wuyong-task-wizard` 懒加载，不进入用户可见 skill 列表。

## Safety Rules

- 默认不 commit、不 push、不 force push。
- 新分支只接受用户当前指令的显式创建要求；缺少时禁止创建，也禁止任何明示、暗示、建议、咨询或命名询问。创建 PR 永久禁止。
- 普通 repo-scoped 工程写入使用隐式 allow Policy Decision；只有高风险边界向用户展示 `needs_user_decision|block`。
- 完成声明前必须经过 Verification Gate；普通 diff 由实施者做影响检查，只有高风险或用户显式要求时强制独立 Review。
- 直接 `$wuyong-xxx` 的旧式调用必须通过 `internal-modules/legacy-invocation-map.json` 回到 wizard 路由。
