# Observational Context Compression

本规则用于处理 terminal、worker、test、browser artifact listing 等大输出。它是 aiskill-native 的 TACO-inspired cleaning 边界，不 vendor TACO 源码。

## Boundary

- raw evidence remains in `ARTIFACT_ROOT`。
- `CONTEXT_ROOT` receives compressed Markdown observations, runtime ledgers, metadata, summaries, manifests, and artifact links only; raw body remains `ARTIFACT_ROOT`-only。
- compression is not deletion；raw artifact 不能因为压缩而删除、覆盖或不记录。
- 压缩摘要必须包含 source reference 或 artifact link。
- 压缩 event log 只能记录 metadata：命令、长度、状态、规则 ID、artifact link，不记录 raw body。
- compressed Markdown 写入前必须脱敏 token、password、Authorization、Cookie、private key 和数据库连接串密码；无法判断时截断或链接 raw artifact。
- 每一次任务产出写入 `CONTEXT_ROOT` 或 `KNOWLEDGE_ROOT` proposal 前，都必须记录 TACO cleaning status、redaction status、compression status 和 raw artifact / manifest link。
- `truncated` / `redacted` artifact 不能被称作 complete full output；必须用 `raw_artifact_complete=false`、`raw_artifact_integrity` 和 `full_output_recovery_status` 标明 captured / redacted captured output。

## Safety

- 检测到 error/failure/traceback/exception/fatal/permission denied/no such file 等信号时，默认 `preserved_due_to_error`。
- keep patterns 优先于 strip patterns。
- 始终保留 first N / last N。
- 如果 missing detail is detected，emit compression feedback：`need_full_output`，并引导读取 raw artifact。
- confidence below threshold disables rule。
- new or modified rules are proposals unless user authorizes persistence。

## Routing

- raw terminal transcript、worker log、test full output、trace、HAR、screenshot、video、JSON payload：`ARTIFACT_ROOT`。
- compressed Markdown observation、metadata JSON、runtime-output-ledger、artifact links、manifest、run summary：`CONTEXT_ROOT`。
- 稳定、可复用、已验证的 compression rule：默认生成 `knowledge-update-proposal`，不直接写 `KNOWLEDGE_ROOT`。
- artifact manifest 必须记录 `raw_artifact_complete`、`raw_artifact_integrity`、`full_output_recovery_status` 和 `full_output_hint_label`；Markdown summary 只能引用 artifact link，不能内联 raw body。

## V6.0 RTK-inspired additions

- `context_observation_taxonomy.py` 和 `observation_parsers/` 提供内部 taxonomy / parser modules；缺少 `artifact_link` 时必须返回 `blocked`，不能把 compressed observation 当作可信上下文。
- JSON / NDJSON 中出现 `E_VALIDATION`、`error`、`failure`、`exception` 或其他 error-like fields 时，状态必须是 `preserved_due_to_error`，并在 `failures` 保留 error-like fields。
- `context_observation_gain.py` 只能读取本地 event metadata；不联网、不 telemetry、不读取 raw evidence、不采用 economics dashboard。
- `observation_rewrite_plan.py` 只能 suggest，不能自动执行、不能安装 hook、不能 patch shell profile 或 agent settings；普通 `git status` 可建议 `git status --porcelain=v1 -b`。
- `wuyong_observe.py` wrapper 已实现，但只能显式调用并受 Policy Decision / Resume Gate 约束；它可以 streaming tee 到 `ARTIFACT_ROOT`，再把 compressed observation / metadata 写入 `CONTEXT_ROOT/observations/`。
- `wuyong_observe.py` 的 streaming tee 输出若因 capture cap、compressed input cap 或 redaction 改变，必须降级为 captured / redacted captured output，而不是 full output。
- 不吸收 RTK hook install、telemetry、auto rewrite default 或 Rust CLI 产品形态。
- 错误保真优先于 token saving。
