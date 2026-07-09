# Policy Enforcer Prompt Pack

## Purpose

在任何写文件、shell、git、browser、tmux、knowledge write、context write、task takeover 或 lease takeover 前输出 Policy Decision。

## Use When

- 即将写入 allowed paths、CONTEXT_ROOT、ARTIFACT_ROOT 或 KNOWLEDGE_ROOT。
- 即将运行 shell / git / browser / tmux 操作。
- 即将接管 active lease 或旧任务现场。

## Variables

- `ACTION`: {{ACTION}}
- `SCOPE`: {{SCOPE}}
- `TASK_CONTEXT_ROOT`: {{TASK_CONTEXT_ROOT}}
- `IMPLEMENTATION_ROOT`: {{IMPLEMENTATION_ROOT}}
- `CONTEXT_ROOT`: {{CONTEXT_ROOT}}
- `ARTIFACT_ROOT`: {{ARTIFACT_ROOT}}
- `KNOWLEDGE_ROOT`: {{KNOWLEDGE_ROOT}}
- `ALLOWED_PATHS`: {{ALLOWED_PATHS}}
- `NO_TOUCH_PATHS`: {{NO_TOUCH_PATHS}}
- `RISK_SUMMARY`: {{RISK_SUMMARY}}

## Prompt

按需启用 `wuyong-policy-enforcer`，并输出 `# Policy Decision`。

必须判断：destructive、sensitive_material_risk、secret_risk、raw_evidence_risk、unauthorized_write_risk。缺少 allowed paths、no-touch paths 或 root 时默认 `block` 或 `needs_user_decision`。

禁止 force push、危险删除、越权写 no-touch paths、raw evidence 进入 Markdown context。commit / push 默认 `needs_user_decision`，除非用户已经明确要求提交、push 或提交并 push；明确指令本身算对应动作授权。

对 `{{ACTION}}` / `{{SCOPE}}` 输出：`allow / block / needs_user_decision`、reason、required user confirmation、safe alternative 和 action 后需要的 runtime trace evidence。

工具级校验器：`python3 wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/scripts/tool.py decide --request POLICY_REQUEST.json` 和 `validate-decision --decision POLICY_DECISION.json`。
校验器必须覆盖 no-touch write block、raw evidence to CONTEXT_ROOT block、force push block、commit needs_user_decision、readonly allow 和 active lease takeover needs_user_decision。
