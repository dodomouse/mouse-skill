# Decision Gate Runtime

本目录是 Direct Execution 的确定性用户决策门禁，不是公开菜单、Route Engine 或
Managed Workflow 循环控制器。普通 Bugfix、普通技术选择、仓库内已有答案和存在显著
安全主导选项的情况都自动解决；只有会改变业务结果、范围边界、工作区归属、授权、发布
目标或外部/不可逆风险的真实阻断问题才允许询问用户。

## Decision Request

请求必须符合 `decision-request.schema.json`，至少携带：

```text
decision_id, category, question, blocking_reason, facts_checked[],
alternatives[], recommended_option, dominant_safe_option, impact_on[],
interaction_index, dedupe_key, status
```

`facts_checked` 或 `blocking_reason` 为空时，门禁拒绝发问。`user_authorized=true`、
`answer_available_in_repository=true` 或 `dominant_safe_option=true` 时直接
`auto_resolved`，不会重复确认。普通工程和技术方案选择同样由执行模型自行决定。
准备发问时还必须记录非空的 `evidence_insufficiency`、
`model_cannot_decide_reason`、`answer_impact`、
`recommended_option_not_automatic_reason` 和 `impact_on`；缺任一项均返回
`decision_evidence_incomplete`。

## Direct Decision Session

只有第一次真实问题才懒创建 Session。默认根位于系统临时目录
`wuyong-decision-sessions/`，显式 `session_root` 也必须位于项目仓库之外。Session 文件
权限为 `0600`，只保存 Decision Request 的 SHA-256 指纹、category、交互序号和时间；
不保存 `question`、`blocking_reason`、`alternatives` 或其他原文。

任何会创建、读取或更新 Session 的调用都必须提供可解析的 `repository_root`；Git 工程会
归一化到真实 top-level 后再检查 Session root，避免通过省略参数或传入子目录把 Session
写回项目。完全不访问 Session 的纯 `auto_resolved` 调用可以省略该参数。CLI 的
`resolve` 因必然更新 Session，始终要求 `--repository-root`。

同一 `dedupe_key` 只计数一次。第 1 到第 10 个唯一问题返回
`needs_user_decision`；第 11 个返回：

```json
{
  "status": "blocked",
  "reason": "user_interaction_limit_reached"
}
```

这是用户交互预算，不读取、不写入也不返回 Managed Workflow 的 `max_iterations`。

用户回答后必须调用 `resolve_decision`。它在原 Session 中把对应 fingerprint record
原子更新为 `resolved`，只保存 `resolution_summary` 的 SHA-256，不保存回答原文。
之后相同 `dedupe_key` 即使换一种问法，也返回
`auto_resolved/reuse_resolved` 且不增加计数。若 `user_authorized=true` 用于内联解决一个
既有未决记录，请求还必须提供 `resolution_summary`；门禁同样执行原子 resolved 更新。

## Python 与 CLI

```python
from decision_gate import evaluate_decision, resolve_decision

result = evaluate_decision(
    request,
    decision_session_id=prior_session_id,
    session_root=temporary_session_root,
    repository_root=repository_root,
)

resolved = resolve_decision(
    prior_session_id,
    dedupe_key,
    resolution_summary,
    session_root=temporary_session_root,
)
```

```bash
python3 decision_gate.py evaluate \
  --input-file decision-request.json \
  --repository-root <repo> \
  --session-root <temporary-root>

python3 decision_gate.py resolve \
  --decision-session-id <id> \
  --dedupe-key <key> \
  --resolution-summary <summary> \
  --repository-root <repo> \
  --session-root <temporary-root>
```

最低验证：

```bash
python3 scripts/run_decision_gate_selftest.py
```
