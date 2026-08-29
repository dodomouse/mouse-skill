# Lifecycle

## Admission States

- `not-required`：Direct/non-managed；对本 Module 成功 no-op，零 Task Context 持久化、零 Task Context
  加载；Wizard 的独立 bounded Session Store 不属于本 Module。
- `control-only`：Managed 兼容/控制检查；成功 no-op，`no-runtime-artifact`。
- `admitted`：Workflow Admission 返回 `contract-required|full-runtime`，路径边界可写，
  `task_persistence_required=true`，允许建立 project-local snapshot。
- `blocked`：必要的 Slice、Policy、Path 或安全原语缺失；失败且零 Task Context 写入，不得尝试降级
  写入其他 root。`route-not-ok` 同样是失败且零 Task Context 写入，不能转成 `not-required` 或成功 no-op。

内部分类名称和任务规模不能单独把状态推进到 `admitted`；所有 control-only 或 blocked
路径都保持零 Task Context 写入。Wizard Session Store 的 checkpoint/finish 独立执行，不改变 admission。

## Snapshot States

- `missing`：尚无快照；只有 `admitted` 状态可以首次创建。
- `current`：唯一 `current-context.md` 已通过完整校验。
- `updating`：使用最近 `revision` 与完整 Markdown `digest` 做 CAS 更新；完整验证 historical
  snapshot base 的 envelope/CAS 身份，但允许其 workflow-state hash 已被合法推进后的
  canonical state 替换，并把新候选重新绑定到当前 state。
- `conflict`：CAS、路径身份或并发锁检查失败；保留旧 current snapshot。
- `blocked-platform`：宿主既不满足 POSIX `dir_fd`、`O_NOFOLLOW|O_NONBLOCK`、
  directory `flock` 与 inode revalidation，也不满足 Windows verified-parent handle、
  reparse rejection、named mutex 与 handle-based atomic rename；不使用
  check-then-open 或用户目录 fallback。

## Flow

1. Wizard 完成 Instruction Analysis、Scope/Policy/Path 判断并选出 Direct 或 Managed。
2. Direct 直接执行；不加载本 module，不创建快照。
3. Managed 先执行 Workflow Admission；`control-only` 作为成功 no-op 到此停止且零写；
   `blocked|route-not-ok` 作为失败到此停止且零写。
4. `contract-required|full-runtime` 且边界满足后，bridge 只在 checkpoint context 四参数
   all-or-none 满足时生成 `wuyong-checkpoint-admission/v1`，绑定 canonical
   root、project/task、route、slice、intent 与 admission v2 decision。checkpoint
   driver `wuyong-wizard-context-checkpoint/v3` 从 canonical state path、安全重读并
   验证的 state/admission 自动物化 exact `wuyong-workflow-checkpoint-binding/v1`，
   绑定 workflow/run/slice/status 与 admission digest；`--workflow-binding` 只作可选
   exact 一致性审计，生产调用方无需手工构造。driver 验证完整
   route/admission/binding/state 链后调用 `bind_managed_checkpoint(...)`，生成
   不可序列化/持久化的 `TrustedPersistenceBinding`。binding 绑定
   project/task/root/route/admission/workflow/run/slice/status/state；只有
   `save_snapshot(..., authorization=binding)` 且 v4 snapshot 全部一致时才可
   exclusive create 或 bound CAS update。CLI/低层直接 save、外部自造 binding 和
   Direct/control-only 请求 binding 一律拒绝。
5. 每次 checkpoint 先形成完整候选并验证，再 flush/fsync，最后原子替换
   `snapshot/current-context.md`；更新必须通过 CAS。CAS update 对 historical base 完整校验
   snapshot envelope、revision 与 full Markdown digest，但不要求它记录的、已被后续合法推进
   替换的 workflow-state hash 仍为 live。候选必须严格绑定 checkpoint driver 已验证的当前
   canonical state，commit 后的 current snapshot 还必须按该 live state 再次完整验证；错误
   state 或 CAS 都在替换前失败并保持旧 current snapshot 不变。
6. 每次 resume/list/validate 都通过平台安全存储 adapter 从已验证父目录重新打开并校验
   这一份 current snapshot；POSIX 使用 anchored descriptor，Windows 使用拒绝 reparse
   point 的相对 handle；读取前后复验 regular-file 类型、目录项/打开对象 identity 及
   size/mtime/ctime。如其引用
   workflow state，还必须重新打开 canonical
   `codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json`，
   校验大小不超过 16 MiB、regular file、非 symlink、inode revalidation，并对本次
   bytes 重算 SHA-256。canonical state 顶层校验 `workflow_id`、`run_id`，checkpoint
   `slice_id` 校验到真实 `admission_id` 及可选 `snapshot_binding` work-unit 投影；legacy
   state 才校验历史顶层 `slice_id`。其
   canonical path/bytes digest 同时受 workflow binding、admission、v4 snapshot 与
   trusted persistence binding 约束；跨 project/task/route/slice/workflow/run/state 的 replay 或替换必须
   fail closed。之后再检查 workspace drift、适用 gate 和当前授权；禁止从
   backup/history 猜测状态。
7. snapshot 当前写 schema 为 v4。v3 只允许 resume/list/validate；继续写入必须取得新的
   v1 admission、driver 自动物化的 trusted persistence binding，并以 v3 revision + 完整 Markdown digest
   做 CAS，成功后迁移为 v4。旧 CLI、缺少 binding 或不绑定 identity 的更新不得改写 v3。
8. closeout 前保存最终 snapshot，但只有双重 authority 同时成立：
   `validation.status=pass`、`validation.completion_decision=completed`、
   `validation.pending=[]`、`blockers=[]` 且 acceptance matrix 全部 `pass`，snapshot
   才能进入 `status=completed|closed`；workflow state 还必须为
   `status=closed_done` / `completion_decision=done`。任一侧不足都 fail closed，且不能
   替代 Verification Gate。

domain-separated digest 是无密钥 SHA-256，不提供数字签名/HMAC 的来源认证，也没有
nonce/freshness 语义；它不能单独排除同一 exact binding 的旧 packet。边界内 replay
控制依赖 exact identity、canonical path、secure revalidation、trusted persistence binding 与 CAS；
外部恶意输入需要额外可信签名/attestation。
trusted persistence binding 本身只是 fail-closed API discipline / accidental-misuse guard，不是同进程
tamper-resistant security capability；任意同进程 Python introspection 或
`object.__setattr__` 属信任边界内并可能绕过封装。

旧的全局 task-number、queue、resume-card 与 run-record 生命周期已删除，不得由当前
Module 读取、写入或恢复。
