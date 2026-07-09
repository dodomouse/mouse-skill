# Context Budgeter Prompt Pack

## Purpose

让 `$wuyong-task-wizard 123456` 走 minimal bootstrap，作为 Codex 原生长对话 resume 的轻量替代机制。

## Use When

- 用户用 6 位任务编号恢复任务。
- 当前 route / phase 需要决定哪些 Markdown summary 可以按需加载。
- 需要明确 forbidden loads 和 deferred_files。

## Variables

- `GLOBAL_TASK_NO`: {{GLOBAL_TASK_NO}}
- `RUN_ID`: {{RUN_ID}}
- `TASK_CONTEXT_ROOT`: {{TASK_CONTEXT_ROOT}}
- `CONTEXT_ROOT`: {{CONTEXT_ROOT}}
- `ARTIFACT_ROOT`: {{ARTIFACT_ROOT}}
- `KNOWLEDGE_ROOT`: {{KNOWLEDGE_ROOT}}
- `ROUTE_PHASE`: {{ROUTE_PHASE}}
- `NEXT_NEED`: {{NEXT_NEED}}

## Prompt

按需启用 `wuyong-context-budgeter`。恢复默认 `minimal bootstrap`，必须输出 `resume_load_plan`。

默认 loaded_files 只包含 task-record、resume-card、latest-run、lease、context-links 和必要轻量索引；raw_evidence_loaded=false，task_kb_full_loaded=false，history_runs_loaded=false。

禁止默认加载 raw logs、screenshots、trace payloads、terminal transcript、secret material、large binary artifacts、全量 task-kb、全部历史 run 或所有 skill 文档。

根据 `{{ROUTE_PHASE}}` 和 `{{NEXT_NEED}}` 生成 deferred_files 与 next_on_demand_reads；超过 max_bootstrap_files=12 或 max_bootstrap_bytes=30000 时必须 deferred。

工具级校验器：`python3 wuyong-task-wizard/internal-modules/wuyong-context-budgeter/scripts/tool.py plan --task-record TASK_RECORD.json --links CONTEXT_LINKS.json` 和 `validate-plan --plan RESUME_LOAD_PLAN.json`。
校验器必须确认 `all_skill_docs_loaded=false`，并把 raw logs、screenshots、trace payloads、terminal transcript、secret material 和 large binary artifacts 列入 forbidden_loads。
