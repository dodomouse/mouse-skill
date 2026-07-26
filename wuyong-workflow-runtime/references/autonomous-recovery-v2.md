# Autonomous Recovery v2

## V2.1 hardening contract

- state/dispatcher 进程只持 `WUYONG_AUTONOMOUS_AUTHORITY_KEY` 与 `WUYONG_RUNNER_TELEMETRY_PUBLIC_KEY`；它不得持有 `WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY`。后者是 `autonomous_host_runner.py` 前台 producer 独占的 RSA 私钥材料。私钥一旦出现在 state 进程，准入立即以 `runner_private_key_exposed_to_state_authority` / `authority_keys_not_distinct` 拒绝。
- runner receipt 使用标准库可验证的 RSA PKCS#1 v1.5 + SHA-256。私钥格式固定为 `rsa-v1:<n-hex>:<e-hex>:<d-hex>`，公钥格式为 `rsa-v1:<n-hex>:<e-hex>`，模数不得小于 2048 位。loop 只有公钥验签能力，不包含 runner 签发 API，也不依赖 `cryptography`、PyNaCl 或隐式 pip 包。
- runner telemetry 绑定 loop/attempt/action、admission signature、producer engine、canonical implementation root/cwd、绝对 executable path/hash、命令开始、取消请求、进程终止、证据完成四类时间、absolute deadline、真实 returncode、raw output、真实 diff header/change-set/hash/bytes。调用者 `--cwd` 不能改写 admission，PATH 中的 argv[0] 只在 admission 解析一次并改写为绝对路径；执行前与签发前都复验 executable SHA-256。调用者自报 counts/result 不能替代 producer receipt；旧的 `issue_runner_usage_telemetry()` / `issue_test_result_receipt()` 入口固定 fail closed。
- canonical test result 由 producer 根据实际进程 returncode 机械生成：成功为 `passed_count=1, failed_count=0`，失败或 timeout 为 `passed_count=0, failed_count=1`，`count_semantics=command-exit-status`。maker 自报计数、自造 JSON 或 self-hash 不得形成 progress receipt。
- dispatcher 为每个 action handoff 输出 `execution_deadline_utc`、向下取整并预留进程树取消时间的 `execution_timeout_seconds`，以及 `timeout_enforcement=host-must-cancel-before-deadline`。该 deadline 是执行授权/发起取消的硬边界，不承诺操作系统一定在同一瞬间完成整树终止。只有 `cancellation_requested_at<=deadline` 的 timeout 才可在 `deadline_overrun=true` 时接纳；它必须强制转为 `unknown_outcome`、不可 replay、不可形成 completion candidate。正常成功仍不得越过 deadline，`evidence_completed_at` 可在终止后落盘。
- producer 以无 shell argv 启动命令，使用非 daemon drain 线程持续读取 stdout/stderr；artifact 默认最多保留 8 MiB。receipt 同时记录 `raw_output_bytes`、`raw_output_total_bytes`、`raw_output_limit_bytes` 与 `raw_output_truncated`，因此大输出不会在内存中无界累积，截断也不会冒充完整输出。
- 当前 producer 只执行 canonical verification command，能机械测量一次 subprocess tool call、returncode、time、output 和 diff，不能测量整个 autonomous attempt 的模型 token/cost。它必须把 token/cost 写成 `null` + `unavailable`，不得伪记为 0。这样的真实 receipt 可被 loop 记录，但结果必须终止为 `blocked`，不能进入 retry 或 `verification_candidate`；只有受信 provider adapter 提供 `available` telemetry 后才能签发 budget usage receipt。
- canonical `verification_command` 在 admission 后必须是一个 argv array。legacy string 仅作兼容输入，包含反斜杠路径时拒绝；Windows 路径和带空格参数必须直接以 argv array 表达。Verification Gate 把该 array 视为一条命令，不得逐 token 展开。
- Windows 子进程由共享 containment primitive 的匿名 kill-on-close Job Object 包住：受信 wrapper 在收到目标前完成 Job assignment/identity verification，所有正常或异常返回都清空 Job；不能建立 Job 时拒绝执行。POSIX 所有返回路径清理独立 process group，但 `setsid()` 逃逸仍属于更强 sandbox 的宿主责任。
- 当前 producer 没有受信 workspace diff provider，behavior-write 在执行 verification command 前固定阻断；caller 提供的 unified-diff artifact 不能被签成 actual workspace diff。signed test receipt 的 fail/timeout 覆盖 caller success/pass 自报，Gate command result 必须与 signed argv/returncode/timed_out/status/receipt SHA 一致。
- 该边界以 foreground Codex host 为信任根；worker 不持有任一签名密钥。HMAC 证明“由对应 host authority 记录”，不把模型自报内容变成真实测量，也不替代外部 monotonic/rollback anchor。

按需读取条件：Wizard 收到最终目标且 execution 已授权，或一次已授权执行发生 crash、timeout、test failure、tool failure 等可恢复失败。

## Authority

- public lifecycle：`wuyong-task-wizard`
- admission/state authority：`wuyong-workflow-runtime`
- execution dispatch：foreground `autonomous_host_runner.py` producer；状态机不直接执行命令
- completion authority：Verification Gate
- Ralph role：`compatibility-only-not-execution-backend`

## Admission

只有以下条件同时满足才可 `admitted`：显式 Managed Workflow 或 bounded recovery 授权、final goal、runnable Slice Contract、Policy Decision allow、Path Boundary、Test Oracle pass、verifier contract、canonical absolute `implementation_root`、其内的 `execution_cwd`、可解析且 hash-bound 的 executable、完整 immutable budget envelope、host-only `WUYONG_AUTONOMOUS_AUTHORITY_KEY`，以及已配置的 runner RSA public key。普通 Direct Execution 不进入本状态机。commit/push/publish、credential/production mutation、nested loop、Security/Policy/Path block、runner private key 暴露给 state 进程或需用户业务判断均拒绝。state secret 只属于 host control process，长度至少 32 bytes；runner private key 只属于 producer；二者不得写入 state、artifact、log 或 action subprocess。admission receipt 仅保存 state `authority_key_id`、runner public key/key-id、engine hashes 与 state HMAC。

真实 subagent 不可用时，默认 delegation decision 是 `single_agent_fallback`；当前 owner 可按依赖顺序串行执行 work units，但不能伪造 `runtime_agent_id|spawn_call_id`。只有明确 `real_parallel_required=true` 时，无法形成或证明至少两个不同 assignment/runtime identity、依赖独立、路径无冲突且执行区间重叠的真实委派才使 admission `blocked`；单个 Agent 不满足。

## Policy

```yaml
schema_version: "2.0"
execution_model: foreground-host-mediated
automatic_execution: false
default_continue: true
max_iterations: 10
no_progress_limit: 2
same_failure_limit: 3
max_loop_depth: 1
checkpoint_policy: on_exception
unknown_outcome_policy: reconcile-before-retry
progress_interval_seconds: 30
```

显式更小 iteration budget 可覆盖；超过 10 需要新的预算决策。循环不扩大 allowed paths、side effects、network、Git、publish、credentials 或 production authority。

## State transition

```text
ready/retry_scheduled
  -> running_maker
  -> retry_scheduled | circuit_open | max_iterations | budget_exhausted
  -> unknown_outcome -> retry_scheduled | needs_user_decision | budget_exhausted
  -> verification_candidate -> verified_done | blocked
```

`autonomous_dispatcher.py` 是 canonical 前台 dispatcher。初始化时把完整 acceptance contract、Slice Contract hash、Policy decision id、Oracle/verifier contract、runner public key/key-id 与 immutable deadline/token/cost/tool-call/changed-file/diff-byte budget 写入 admission root，并用 state HMAC 固定。每个 attempt 记录唯一 attempt/idempotency key、action digest/hash、side-effect class、oracle/verifier status、failure fingerprint、evidence links 与 outcome certainty。usage receipt 只能包装已由 runner private key 签名且全部必需预算指标为 `available` 的 telemetry；缺 receipt、伪造 signature、unavailable 指标、累计值不一致或超过预算都 fail closed。

verified progress 不接受 maker 自签或任意 before/after 文件。当前仅 allowlist `progress_kind=test`：before/after 必须各有 RSA-signed `autonomous-test-result` producer receipt，绑定 admitted verification command、attempt/action/oracle、actual returncode/status、机械 counts 与 bounded raw output artifact；runtime 再验证失败数严格下降、通过数不下降，并以 state authority 签发 `autonomous-semantic-progress` receipt。unknown outcome 在 reconciliation 前不可 dispatch 下一轮；非幂等未知副作用转 `needs_user_decision`。

maker/checker 通过只产生 `verification_candidate`。只有当前 canonical Verification Gate 重新执行后输出 `completion_decision=completed`，且完整输出与 receipt/state 一致，才写 `verified_done`。

## Persistence

state 只能写入 ARTIFACT_ROOT 内，最大 10 个 attempts，使用同目录临时文件 + atomic replace。公开 self-hash 仅用于损坏检测，不是信任根。每次 save 都追加 domain-separated `autonomous-runtime-state-transition` HMAC seal，串联前序 signature 并覆盖当前完整 evolving state（包括 pending action、attempt history、usage totals 与 Verification Gate state）；load/resume 同时验证 admission、transition chain、usage/test/progress receipts、累计预算与当前 canonical Verification Gate。删除历史、清零预算或重算公开 hash 均不能通过。

该项目内 transition chain 能阻止对“当前文件”的删改，但单独复制并回放一份更旧、当时合法签名的完整 state 快照，无法仅靠项目内文件判定为 rollback。需要防离线旧快照回放时，host 必须另外维护不可回退的 lease/generation anchor，并在 resume 前比较；未提供外部 monotonic anchor 时不得宣称具备 rollback protection。

## Compatibility

`workflow_wizard_bridge.py` 是受保护的 v1 compatibility classifier；`autonomous_workflow_bridge.py` 调用它后只追加 v2 decision，不可把 v1 blocked 改成 runnable；`autonomous_dispatcher.py` 消费该 decision 并提供 initialize/start/record/reconcile/apply-verification 的可恢复接口。显式 `$wuyong-loop-task` 保留 legacy reader/human checkpoint，不被 v2 默认预算覆盖。
