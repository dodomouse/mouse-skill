# Wuyong Skill Map

本文件记录 repo-managed `wuyong-*` discoverable skills、`wuyong-task-wizard` internal modules 和内部 route template map。

- `source_of_truth: wuyong-skill-versions.md`
- `source_of_truth: wuyong-task-wizard/internal-modules/registry.json`
- `route_source_of_truth: wuyong-task-wizard/references/routing-matrix.md`

这是人工维护的同步视图。修改 discoverable skill registry、internal module registry 或 task-wizard routing matrix 后，必须运行 `python3 scripts/run_skill_map_consistency_selftest.py`。

## Current Shape

- Codex 可发现、可安装的 repo-managed skill：8 个。
- Wizard 内部能力保留在 `wuyong-task-wizard/internal-modules/` 下，使用 `MODULE.md`，不作为可安装 skill 暴露。
- 唯一公开任务执行入口：`wuyong-task-wizard`。用户直接描述目标；wizard 先做 Instruction Analysis，再选择内部 route template。
- `wuyong-business-map` 是可发现业务地图 skill；事实类写作 handoff 给外部 `writer-system` / `Factual Writing Engine`；`wuyong-workflow-runtime` 是 direct advanced / optional route skill；`wuyong-optimize-test` 是测试共变更 Gate；`wuyong-loop-task` 是 explicit loop task facade；`wuyong-check-version` 是外置 skill 版本检查入口。habit、task-context、chrome-access、runtime-execution 已迁入 internal modules。
- `wuyong-runtime-foundation` 已迁入内部 module，不作为可安装 skill 暴露。
- 内部支撑能力由 wizard 按 route / phase 懒加载。

## Discoverable Skill Inventory

| Skill | Version | Function |
| --- | --- | --- |
| `wuyong-task-wizard` | `2.28` | 唯一公开任务入口：无菜单接收任务指令或用 6 位任务编号恢复，先完整分析、拆分并发/串行任务，并由 workflow runtime、内置 habit、playdown 和 verification gate 控制执行。 |
| `wuyong-habit-ultra` | `0.6` | 兼容入口：严格映射到 canonical wuyong-habit + profile=ultra，保留显式旧 skill 调用。 |
| `wuyong-code-map` | `0.8` | 系统代码地图能力：建立跨层影响、业务行为、架构依赖、测试覆盖和运行证据链，并生成/审查静态图谱。 |
| `wuyong-business-map` | `0.3` | 业务地图和业务知识图谱能力：默认允许联网检索公开资料，治理 source registry、claim-source、ontology、graph、验证缺口和文档生成。 |
| `wuyong-workflow-runtime` | `1.2` | 动态工作流编排 facade：作为 wizard 可执行任务的全局控制层，在当前 active slice 内生成 Workflow Runtime Contract，并消费 runtime foundation 的 runner、spawn、cache 和 primitives。 |
| `wuyong-optimize-test` | `0.1` | 测试共变更 Gate / Test Co-change Gate：为当前工程维护 test/ 目录、检查行为代码改动是否同步测试，并把验证证据登记到 test-manifest。 |
| `wuyong-loop-task` | `0.1` | 显式调用的 Loop Task 设计入口：把长期工程任务整理成发现、交付、验证、持久化、调度五步循环，并交由 workflow runtime / verifier / evidence gate 受控推进。 |
| `wuyong-check-version` | `0.1` | 外置 skill / 能力包版本检查：检查 superpowers、cli-anything、ralph-codex 等第三方 skill 是否有上游更新，只提示升级建议，不自动升级。 |

## Internal Module Inventory

内部 module 由 `wuyong-task-wizard` 通过 `scripts/internal_module_loader.py` 按 route / phase 选择；它们不能出现在 Codex discoverable skill inventory 中，也不要求用户直接记忆或选择。

| Module | Version | Role | Entry |
| --- | --- | --- | --- |
| wuyong-bugfix-discipline | 0.3 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-bugfix-discipline/MODULE.md` |
| wuyong-change-impact-reviewer | 0.3 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-change-impact-reviewer/MODULE.md` |
| wuyong-chrome-access | 0.2 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-chrome-access/MODULE.md` |
| wuyong-ci-adapter | 0.2 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-ci-adapter/MODULE.md` |
| wuyong-closeout-sync | 0.6 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-closeout-sync/MODULE.md` |
| wuyong-codereview | 0.3 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-codereview/MODULE.md` |
| wuyong-context-budgeter | 0.4 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-context-budgeter/MODULE.md` |
| wuyong-correction-memory | 0.5 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-correction-memory/MODULE.md` |
| wuyong-diagnose-loop | 0.4 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-diagnose-loop/MODULE.md` |
| wuyong-diagram-designer | 0.1 | communication-artifact | `wuyong-task-wizard/internal-modules/wuyong-diagram-designer/MODULE.md` |
| wuyong-environment-doctor | 0.2 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-environment-doctor/MODULE.md` |
| wuyong-evidence-guardian | 0.8 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-evidence-guardian/MODULE.md` |
| wuyong-external-reference-intake | 0.2 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-external-reference-intake/MODULE.md` |
| wuyong-frontend-business-map | 0.3 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/MODULE.md` |
| wuyong-habit | 1.2 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-habit/MODULE.md` |
| wuyong-habit-full | 2.8 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-habit-full/MODULE.md` |
| wuyong-habit-lite | 2.4 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-habit-lite/MODULE.md` |
| wuyong-hmex-intake | 0.5 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-hmex-intake/MODULE.md` |
| wuyong-interface-designer | 0.5 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-interface-designer/MODULE.md` |
| wuyong-knowledge-distiller | 0.3 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-knowledge-distiller/MODULE.md` |
| wuyong-knowledge-router | 0.6 | evidence-knowledge | `wuyong-task-wizard/internal-modules/wuyong-knowledge-router/MODULE.md` |
| wuyong-operation-guardrails | 0.5 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-operation-guardrails/MODULE.md` |
| wuyong-policy-enforcer | 0.4 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/MODULE.md` |
| wuyong-runtime-execution | 0.1 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-runtime-execution/MODULE.md` |
| wuyong-runtime-foundation | 0.1 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/MODULE.md` |
| wuyong-runtime-trace | 0.4 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-runtime-trace/MODULE.md` |
| wuyong-skill-auditor | 1.10 | audit | `wuyong-task-wizard/internal-modules/wuyong-skill-auditor/MODULE.md` |
| wuyong-slice-contract | 0.2 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-slice-contract/MODULE.md` |
| wuyong-task-context | 0.14 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-task-context/MODULE.md` |
| wuyong-task-playdown | 5.8 | execution-mode | `wuyong-task-wizard/internal-modules/wuyong-task-playdown/MODULE.md` |
| wuyong-tdd-slice | 0.4 | execution-support | `wuyong-task-wizard/internal-modules/wuyong-tdd-slice/MODULE.md` |
| wuyong-testcase-normalizer | 0.5 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-testcase-normalizer/MODULE.md` |
| wuyong-verification-orchestrator | 0.3 | internal-support | `wuyong-task-wizard/internal-modules/wuyong-verification-orchestrator/MODULE.md` |
| wuyong-vertical-slice-planner | 0.5 | task-intake | `wuyong-task-wizard/internal-modules/wuyong-vertical-slice-planner/MODULE.md` |

## Internal Route Template Map

| Internal route template | Trigger signal | Module loading rule |
| --- | --- | --- |
| healthcheck | repository healthcheck、install check、registry validation 或 selftest request | `internal_module_loader.py route healthcheck` |
| bugfix | defect、failure、regression、test red 或明确修复请求 | `internal_module_loader.py route bugfix` |
| code-analysis | code map、impact analysis、review、architecture / dependency scan、security-sensitive inspection | `internal_module_loader.py route code-analysis` |
| small-task | bounded implementation、documentation update、small refactor 或 local cleanup | `internal_module_loader.py route small-task` |
| large-playdown | long-running objective、multi-slice implementation、broad migration 或 plan-first execution | `internal_module_loader.py route large-playdown` |
| takeover | 6 位任务编号恢复、existing Codex handoff、missing context reconstruction 或 resume preflight | `internal_module_loader.py route takeover` |
| execution.runtime | explicit runtime execution intent 或 workflow-runtime 已物化 `work_unit` | `internal_module_loader.py route execution.runtime` |
| execution.test-cochange | behavior code/test co-change gate 或 publish 前测试映射检查 | `internal_module_loader.py route execution.test-cochange` |

## Install Rule

根安装脚本只安装 `wuyong-skill-versions.md` 注册的 discoverable skills。内部 modules 由 `wuyong-task-wizard` 懒加载，不进入用户可见 skill 列表。

## Safety Rules

- 默认不 commit、不 push、不 force push。
- Wizard route 中涉及写文件、shell、git、browser、tmux、context/knowledge 写入或 takeover 时，必须先有 Policy Decision。
- 完成声明前必须经过 Verification Gate；有 diff 时必须经过 Change Impact Review。
- 直接 `$wuyong-xxx` 的旧式调用必须通过 `internal-modules/legacy-invocation-map.json` 回到 wizard 路由。
