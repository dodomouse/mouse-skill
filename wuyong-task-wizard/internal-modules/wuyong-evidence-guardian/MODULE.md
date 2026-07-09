---
name: wuyong-evidence-guardian
description: 当用户需要规划、收集、索引和校验证据，维护 evidence manifest，执行 ARTIFACT_ROOT / CONTEXT_ROOT 分流，并防止 raw logs、截图、trace、JSON、录屏或二进制材料污染 Markdown-only context 时使用。
---

# wuyong-evidence-guardian

`wuyong-evidence-guardian` 负责证据边界和 manifest。

## 优先入口

- Evidence manifest 模板：`templates/evidence-manifest/template.md`
- Knowledge proposal 模板：`templates/knowledge-update-proposal/template.md`
- 浏览器与会话证据规则：`references/browser-session-artifacts.md`
- Observational context compression：`references/observational-context-compression.md`
- Playdown 契约：`wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/workspace-structure.md`

## 核心约束

- playdown 原始证据优先写 `ARTIFACT_ROOT`。
- `CONTEXT_ROOT` 只保存 Markdown evidence manifest、artifact links、hash、命令和结论。
- raw evidence 必须写到 `ARTIFACT_ROOT`、artifact/evidence 目录或用户指定路径。
- Markdown context 不保存 raw artifact，只保存 manifest、hash、路径、命令和结论。
- 每一次任务产出都必须产生 runtime evidence record；记录必须说明 output id、run id、TACO 清洗状态、raw artifact / manifest link、CONTEXT_ROOT summary link、KNOWLEDGE_ROOT proposal link 或 blocked reason。
- Runtime Observation Contract 是运行态证据的最小 gate：只允许受控 readonly observation，记录 observation / output id、run id、source/tool/agent、redaction_required、compression status、raw artifact link/hash、summary link 或 blocked reason；write credentials 或 mutation 默认 blocked。
- Communication artifacts 不是 raw evidence；status、handoff、report、review summary 和 closeout 只能引用 manifest / artifact link，并标明 audience、owner、redaction status、known risks 和 next decision。
- 缺 fresh context、缺 artifact link、缺 owner、缺清洗状态或 observation 越权时，证据状态只能是 `blocked` / `needs-review` / `unverified`，不能写 `pass`。
- evidence guardian 负责把 raw artifact 转成 Markdown evidence manifest。
- observational context compression 只生成 Markdown 摘要和 metadata event；raw artifact 不能因为压缩而丢失、覆盖或不记录。
- RTK-inspired gain / rewrite / wrapper 能力只是内部证据分流辅助，不新增公开入口；gain 统计只读本地 event metadata，不联网、不 telemetry。
- rewrite planner 只能输出 suggest-only plan，不能自动执行、安装 hook、修改 shell profile 或默认改写命令。
- `scripts/wuyong_observe.py` wrapper 只能显式调用，并且必须受 Policy Decision、Resume Gate、allowed_paths / no_touch_paths 和 root 授权约束。
- 不吸收 RTK hook install、telemetry、auto rewrite default 或 Rust CLI 产品形态。
- 压缩不是删除；`CONTEXT_ROOT` 只能保存 compressed observation、runtime ledger、summary、manifest 和 artifact links。
- 错误保真优先于 token saving；error、failure、traceback、fatal、stderr/stdout 语义、exit code 和 full-output recovery 必须可追溯到 raw artifact。
- 如果压缩隐藏了关键信息，必须标记 `compression_feedback: need_full_output` 并链接 raw artifact。
- 最终输出前必须执行 Evidence Compression Gate 或等价检查：claim 必须有 `evidence_refs`，high / critical claim 不能只有摘要，禁压内容不能出现 `compression_status=compressed`，code review claim 必须有 diff / 行号 / 触发条件，业务规则 claim 必须有来源。
- 如果 high / critical claim 缺少 `artifact_link` 或 `source_reference`，gate 必须失败或标记 `recall_required_before_final`，不得把 summary-only 结论写成 PASS。
- 浏览器证据中的 screenshots、videos、HAR、traces、console logs、DOM dumps、accessibility snapshots、cookies、localStorage、sessionStorage、profiles 和 auth state 都是 raw artifacts。
- 交互会话证据中的 tmux scrollback、pane captures、terminal transcripts、REPL history 和 worker logs 都是 raw artifacts。
- pass、partial、blocked、unverified 必须分开。
- 不保存 secret、token、账号密码、cookie、私钥。

## 标准流程

1. 确认显式 `ARTIFACT_ROOT` 和 Markdown context 边界。
2. 记录验证命令、输入、输出摘要和 artifact 路径。
3. 对运行态观察执行 Runtime Observation Contract，确认 readonly、redaction、artifact route 和 blocked reason。
4. 为每条结论绑定证据。
5. 标记缺失证据和不可验证部分。
6. 对 browser、tmux、terminal、HAR、trace、screenshot、video、DOM dump 和 auth state 做 secret/token/cookie 风险标记。
7. 对 terminal / worker / test 大输出按 observational context compression 规则路由：raw 写 artifact，compressed Markdown / ledger / summary 写 context，metadata event 不含 raw body。
8. 如需 gain summary，只读取 metadata event；如需 rewrite plan，只输出 suggestion；如需 wrapper，先确认 explicit invocation、Policy Decision 和 Resume Gate。
9. 对所有写入 `CONTEXT_ROOT` 或 `KNOWLEDGE_ROOT` proposal 的产出执行 TACO / RTK-inspired cleaning / redaction / compression status 标记。
10. 对最终 claims 执行 Evidence Compression Gate，缺 raw evidence link、高风险 summary-only 或 forbidden compression violation 时阻断完成声明。
11. 把可复用结论交给 `wuyong-knowledge-router`。

## 按需读取

- `references/browser-session-artifacts.md`：需要处理浏览器、Web 测试、agent-browser、Playwright、tmux、终端 transcript、HAR、trace、截图、视频、cookie、storage 或 auth state 证据时读取。
- `references/observational-context-compression.md`：需要处理 terminal / worker / test / artifact listing 大输出压缩、gain metadata、rewrite suggest-only plan、explicit wrapper gate、`need_full_output` 或 compression rule proposal 时读取。

## 交付与验证

交付包含 evidence manifest、artifact links、验证边界、缺失证据、未验证项和下一步最小动作。
