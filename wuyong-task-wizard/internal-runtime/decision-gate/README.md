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

新分支是不可询问红线。Decision Gate 会检查用户可见的 `question`、`alternatives` 和
`recommended_option`，拒绝任何明示、暗示、建议、咨询创建或命名新分支的请求；
调用方不得换措辞绕过。只有用户当前指令已经显式要求创建新分支时，执行层才可在不提问
的前提下使用该授权。创建 PR 永久禁止，Decision Gate 同样拒绝询问或建议创建 PR。

## 可信任务身份与 Direct Decision Session

宿主先调用 `create-task`，在仓库外的固定任务注册根生成不可由普通用户字符串冒充的
`task_interaction_id` 和 `wizard_invocation_id`。仓库身份由 canonical repository root
与 Git common dir 计算。第一次真实问题才懒创建 Session，并绑定：

```text
task_interaction_id
repository_identity_sha256
wizard_invocation_id
created_by=wizard-host-wrapper
```

同一任务只有一个 active Session。即使调用方漏传 `decision_session_id` 或换用另一个
`session_root`，门禁也会从固定 active index 找回原 Session；不同任务各自计数，不同
仓库不能复用 Session 或 resolved receipt。Session root 始终位于仓库外，文件权限为
`0600`，只保存请求/选项/选择摘要的 SHA-256、category、交互序号和时间，不保存问题、
答案、token、cookie、密码或其他敏感原文。

Session 生命周期为 `active | closed | expired | abandoned`。Wizard 最终报告或明确取消
后关闭；过期或关闭的 Session 不接受新问题。锁文件携带随机 owner、PID 与创建时间；
只有确认进程不存在或锁已过期时才能原子回收，单纯等待超时不能删除仍存活的锁。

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
原子更新为 `resolved`，只保存摘要 Hash，并生成绑定仓库、任务、Session、Decision、
选项与交互序号的最小内部 receipt，不保存回答原文。
之后相同 `dedupe_key` 即使换一种问法，也返回
`auto_resolved/reuse_resolved` 且不增加计数。若 `user_authorized=true` 用于内联解决一个
既有未决记录，请求还必须提供 `resolution_summary`；门禁同样执行原子 resolved 更新。

## Python 与 CLI

```python
from decision_gate import create_task_identity, evaluate_decision, resolve_decision

identity = create_task_identity(repository_root=repository_root)
result = evaluate_decision(
    request,
    task_interaction_id=identity["task_interaction_id"],
    session_root=temporary_session_root,
    repository_root=repository_root,
)

resolved = resolve_decision(
    decision_session_id,
    dedupe_key,
    resolution_summary,
    task_interaction_id=identity["task_interaction_id"],
    repository_root=repository_root,
)
```

```bash
python3 decision_gate.py create-task --repository-root <repo>

python3 decision_gate.py evaluate \
  --input-file decision-request.json \
  --task-interaction-id <trusted-id> \
  --repository-root <repo> \
  --session-root <temporary-root>

python3 decision_gate.py resolve \
  --decision-session-id <id> \
  --task-interaction-id <trusted-id> \
  --dedupe-key <key> \
  --resolution-summary <summary> \
  --repository-root <repo> \
  --session-root <temporary-root>

python3 decision_gate.py close \
  --task-interaction-id <trusted-id> \
  --repository-root <repo> \
  --lifecycle-status closed
```

最低验证：

```bash
python3 scripts/run_decision_gate_selftest.py
```
