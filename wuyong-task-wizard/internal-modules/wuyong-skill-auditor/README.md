# wuyong-skill-auditor

## 定位

审计本仓库自维护 skill 和外部 upstream skill 采用建议，确保符合 `CUSTOM_SKILL_SPEC.md`、版本索引、no-vendor 和验证要求。

## 适用场景

- 审计新增或修改的 `wuyong-*` skill。
- 检查 `wuyong-skill-versions.md` 与 `VERSION` 是否一致。
- 审计 upstream skill，只记录来源、风险和采用建议。

## 不适用场景

- 复制第三方 skill 源码。
- 修改业务项目代码。
- 替代单个 skill 的领域验证。

## 输入

- 仓库根目录。
- 待审计 skill 名称或 upstream audit 文档。
- `CUSTOM_SKILL_SPEC.md` 和 `wuyong-skill-versions.md`。

## 输出

- pass / partial / blocked / unverified 审计结论。
- 问题、证据、风险和建议动作。
- 集群审计和版本审计结果。

## 与其他 wuyong skill 的关系

- 配合 `wuyong-knowledge-router` 判断审计结论是否进入知识提案。
- 配合 `wuyong-evidence-guardian` 维护审计证据 manifest。
- 本地集群审计优先运行 `scripts/audit_skill_cluster.py`。
- Cluster flow dry-run 使用 `scripts/run_cluster_flow_selftest.py` 验证 8 个支撑 skill 的文档链路。
- Prompt pack / runbook 审计使用 `scripts/render_prompt_pack.py` 和 `scripts/run_prompt_pack_selftest.py`。
- Profile / path contract 审计使用 `scripts/validate_profile.py` 和 `scripts/run_profile_selftest.py`。
- One-command healthcheck / CI 审计使用 `scripts/run_all_checks.py` 和 `.github/workflows/ci.yml`。
- v0.8 执行期 skill 审计覆盖 `wuyong-tdd-slice`、`wuyong-diagnose-loop`、`wuyong-operation-guardrails`、`wuyong-knowledge-distiller` 的 install scripts、self-tests、templates、no-vendor、dangerous command guardrail context 和 prompt pack coverage。
- v0.9 synthetic execution flow 审计使用 `scripts/run_execution_flow_selftest.py` 和 `scripts/audit_skill_cluster.py --include-execution-flow-selftest`。
- v1.1 interactive task wizard 审计使用 `scripts/run_task_wizard_selftest.py`，并检查 question bank、task classification、routing matrix、output template、task-wizard prompt pack 和 task wizard selftest。
- v1.2 conversation-first task wizard 审计检查空白激活、首轮问题、缺失信息、任务分级、不直接执行，以及不要求用户自己渲染 prompt。
- v1.3 bugfix discipline 审计覆盖 `wuyong-bugfix-discipline`，检查 bug 修复纪律、surgical diff、reproduction、success criteria、prompt pack 和 selftest。
- v1.4 unified public entry 审计覆盖 `wuyong-task-wizard`，检查 5 项主菜单、中文编号选项、bugfix/healthcheck/takeover 合并入口、当前对话内继续执行，以及不要求用户选择内部 skill 名称。
- v1.5 orphan takeover 审计覆盖 `wuyong-task-wizard`，检查第 5 菜单、takeover protocol、takeover report template、no-context selftest，以及 takeover 默认只读。
- v1.5 default closeout sync 审计覆盖 closeout hook、`wuyong-closeout-sync`、task wizard 默认收尾、prompt pack、selftest 和 no extra public menu。
- v1.6 root storage layout 审计覆盖 CONTEXT_ROOT / ARTIFACT_ROOT / KNOWLEDGE_ROOT 的 existing governance、migration proposal、initialization 和 path contract。
- v1.7 canonical internal skill coverage 审计覆盖 `wuyong-task-wizard/references/internal-skill-coverage.md`、routing matrix 中完整 canonical skill names，以及 healthcheck 对 `wuyong-skill-auditor`、`scripts/audit_skill_cluster.py` 和 `scripts/run_all_checks.py` 的关联。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-skill-auditor/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-skill-auditor\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-skill-auditor/scripts/self-test.sh
python3 scripts/run_all_checks.py
python3 scripts/run_all_checks.py --include-install
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/audit_skill_cluster.py
python3 scripts/run_cluster_flow_selftest.py
python3 scripts/render_prompt_pack.py --list
python3 scripts/run_prompt_pack_selftest.py
python3 scripts/run_profile_selftest.py
python3 scripts/run_execution_flow_selftest.py
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_bugfix_discipline_selftest.py
python3 scripts/run_closeout_sync_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest --include-profile-selftest
python3 scripts/audit_skill_cluster.py --include-execution-flow-selftest
python3 scripts/audit_skill_cluster.py --include-task-wizard-selftest
python3 scripts/audit_skill_cluster.py --include-bugfix-discipline-selftest
python3 scripts/audit_skill_cluster.py --include-closeout-sync-selftest
python3 scripts/audit_skill_cluster.py --include-all-checks
find . -path './wuyong-*/scripts/self-test.sh' -print -exec bash {} \;
```

完整集群审计推荐顺序：

```bash
python3 scripts/run_all_checks.py
python3 scripts/run_all_checks.py --include-install
python3 scripts/audit_skill_cluster.py --include-all-checks
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/audit_skill_cluster.py
python3 scripts/run_cluster_flow_selftest.py
python3 scripts/render_prompt_pack.py --list
python3 scripts/run_prompt_pack_selftest.py
python3 scripts/run_profile_selftest.py
python3 scripts/run_execution_flow_selftest.py
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_bugfix_discipline_selftest.py
python3 scripts/run_closeout_sync_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest --include-profile-selftest
python3 scripts/audit_skill_cluster.py --include-execution-flow-selftest
python3 scripts/audit_skill_cluster.py --include-task-wizard-selftest
python3 scripts/audit_skill_cluster.py --include-bugfix-discipline-selftest
python3 scripts/audit_skill_cluster.py --include-closeout-sync-selftest
find . -path './wuyong-*/scripts/self-test.sh' -print -exec bash {} \;
```
