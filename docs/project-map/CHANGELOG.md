# 工程地图变更记录

本文件记录每次仓库变更对代码结构、代码逻辑和业务功能地图的影响。它是强制维护账本，
不是 release note，也不替代 Git 历史。

## 记录规则

每个仓库变更必须追加一条记录，并包含：

- 日期和提交引用；
- 实际变更范围；
- `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md` 的影响结论；
- 实际更新的地图文件；
- 验证命令和结果；
- 未更新某张地图时的具体理由。

提交引用可写最终 commit SHA、tag，或对尚未创建 commit 的同批变更写
`本次地图 bootstrap 提交（见 Git history）`，避免文档产生自引用 SHA 循环。

## 变更

### 2026-07-26 — 工程地图 bootstrap

```yaml
commit: 本次地图 bootstrap 提交（见 Git history）
baseline_commit: 880ca1c8323436e9cb526d0f04750096721fc4a5
change_scope:
  - AGENTS.md
  - docs/project-map/README.md
  - docs/project-map/CODE_STRUCTURE_MAP.md
  - docs/project-map/CODE_LOGIC_MAP.md
  - docs/project-map/BUSINESS_FUNCTION_MAP.md
  - docs/project-map/CHANGELOG.md
map_impact:
  code_structure: created
  code_logic: created
  business_function: created
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - README.md
  - CHANGELOG.md
reason:
  - 建立全工程代码拓扑、执行逻辑和业务能力的长期 AI 导航。
  - 在 AGENTS.md 固化每次仓库变更的地图影响审查和同步要求。
evidence_basis:
  - 当前源码和 Git tracked file inventory
  - wuyong-skill-versions.md
  - wuyong-task-wizard/internal-modules/registry.json
  - README.md / AGENTS.md / WUYONG_SKILL_CLUSTER.md / skill-map.md
  - install scripts / run_all_checks.py / component contracts
verification:
  - "Markdown 相对链接检查：PASS（6 个文件，13 个链接）"
  - "git diff --check -- AGENTS.md docs/project-map：PASS"
  - "python3 scripts/wuyong_skill_versions.py verify：PASS（OK）"
  - "python3 scripts/run_strong_model_wizard_residual_selftest.py：PASS（1783 个可读文件）"
  - "python3 scripts/run_all_checks.py --mode quick --format json --summary-only --progress never：PASS（70/70）"
```

### 2026-07-26 — 独立 review 修正

```yaml
commit: 本次独立 review 修正提交（见 Git history）
reviewed_commit: 8e765b701c6221e89c15467e8f120aa07f1a62db
change_scope:
  - docs/project-map/CODE_STRUCTURE_MAP.md
  - docs/project-map/CODE_LOGIC_MAP.md
  - docs/project-map/BUSINESS_FUNCTION_MAP.md
  - docs/project-map/CHANGELOG.md
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_findings:
  - 把 Change Impact Review 和地图同步放到最终 Verification Gate 之前。
  - 把已授权的发布动作放到 Final Reporting 之前，使报告包含真实发布结果。
  - 明确 CodexMgr 前端可写 task queue metadata，但不能直接执行工程动作。
  - 为本修正提交建立独立地图变更记录，不与 bootstrap 记录混合。
  - 仅在存在仓库 Diff 时执行地图同步；只读任务不写地图或变更账本。
  - 使用 Scope Session 的本任务 actual_changed_files 分流，不把任务前 Dirty Patch 当作任务变更。
  - 仅在 Mouse Skill 本仓维护时同步本目录，其他目标仓库服从各自合同。
  - 只有 Verification decision=pass 才允许进入发布，非 PASS 直接 Final Reporting。
  - 统一 Managed Workflow 详细逻辑和业务场景与主生命周期的影响审查、地图同步和最终 Gate 顺序。
evidence_basis:
  - Wizard 和仓库的 Verification Gate / Final Reporting / Publish 合同
  - codexmgr/frontend/src/api/client.ts
  - codexmgr/frontend/src/components/TaskQueueModal.tsx
  - codexmgr/backend/codexmgr/app.py
  - 五轮独立 Codex commit review
review_resolution: 已逐项核对并落实接受项
verification:
  - "Markdown 相对链接检查：PASS（6 个文件，13 个链接）"
  - "git diff --check：PASS"
  - "python3 scripts/wuyong_skill_versions.py verify：PASS（OK）"
  - "python3 scripts/run_strong_model_wizard_residual_selftest.py：PASS（1783 个可读文件）"
  - "python3 scripts/run_all_checks.py --mode quick --format json --summary-only --progress never：PASS（70/70）"
publish_rule: amend 后的完整修正提交必须在 push 前重新通过独立 commit review
```
