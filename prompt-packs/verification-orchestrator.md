# Verification Orchestrator Prompt Pack

## Purpose

把 acceptance criteria 映射成 test / lint / typecheck / build / manual / artifact / static-review，并输出 completion_decision。

## Use When

- closeout 前必须使用。
- bugfix、tdd-slice、playdown gate、CI recovery 或文档同步需要完成判定。
- 需要防止 smoke validation 冒充完整验收。

## Variables

- `GLOBAL_TASK_NO`: {{GLOBAL_TASK_NO}}
- `RUN_ID`: {{RUN_ID}}
- `ACCEPTANCE_CRITERIA`: {{ACCEPTANCE_CRITERIA}}
- `CHANGED_FILES`: {{CHANGED_FILES}}
- `RUNTIME_TRACE`: {{RUNTIME_TRACE}}
- `EVIDENCE_MANIFEST`: {{EVIDENCE_MANIFEST}}
- `AVAILABLE_COMMANDS`: {{AVAILABLE_COMMANDS}}

## Prompt

按需启用 `wuyong-verification-orchestrator` 并输出 Verification Gate。

为 `{{ACCEPTANCE_CRITERIA}}` 生成 acceptance_matrix：criterion、verification_method、command、evidence、result、reason。读取 runtime trace `{{RUNTIME_TRACE}}` 和 evidence manifest `{{EVIDENCE_MANIFEST}}`，必要时按需调用 ci-adapter 或 environment-doctor。

completion_decision 只能是 completed / partial / blocked / unverified。只要存在 blocked、partial 或 unverified 的关键 criterion，就不得声称已完成，并必须列 cannot_claim_done_reasons。

工具级校验器：`python3 wuyong-task-wizard/internal-modules/wuyong-verification-orchestrator/scripts/tool.py plan --criteria ACCEPTANCE.json`、`decide --matrix ACCEPTANCE_MATRIX.json` 和 `validate --matrix ACCEPTANCE_MATRIX.json`。
校验器必须保证没有 acceptance_matrix、任一 criterion blocked / unverified、smoke-only、completed 缺 evidence、changed_files 缺 Change Impact Review 时都不能 completed。
