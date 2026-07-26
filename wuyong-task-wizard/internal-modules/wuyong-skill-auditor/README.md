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
- 执行支持审计覆盖保留的确定性工具，以及 Wizard 内建 Bug/Test/Review/Verification 规则。
- v0.9 synthetic execution flow 审计使用 `scripts/run_execution_flow_selftest.py` 和 `scripts/audit_skill_cluster.py --include-execution-flow-selftest`。
- 当前 Wizard 合同审计检查唯一公开入口、no-menu Instruction Analysis、Direct Execution 默认路径、Managed Workflow 准入边界、按风险测试与 review，以及 Verification Gate。
- 普通 Direct Execution 必须保持零默认计划、零默认 runtime artifact、零默认用户确认，并且不得默认加载 closeout、reviewer 或 workflow。
- Closeout Sync 仅用于 Managed Workflow、resume、publish 或显式 knowledge sync；Bug/Test/Review 规则直接属于 Wizard，不恢复独立 discipline module。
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
python3 scripts/audit_skill_cluster.py --include-flow-selftest
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest --include-profile-selftest
python3 scripts/audit_skill_cluster.py --include-execution-flow-selftest
python3 scripts/audit_skill_cluster.py --include-task-wizard-selftest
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
python3 scripts/audit_skill_cluster.py --include-flow-selftest
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest --include-profile-selftest
python3 scripts/audit_skill_cluster.py --include-execution-flow-selftest
python3 scripts/audit_skill_cluster.py --include-task-wizard-selftest
python3 scripts/audit_skill_cluster.py --include-closeout-sync-selftest
find . -path './wuyong-*/scripts/self-test.sh' -print -exec bash {} \;
```
