# Resume Protocol

`wuyong-task-wizard` 是唯一公开任务执行入口。`wuyong-task-resume` 是唯一公开的工程
项目恢复 alias：它只读加载项目本地唯一快照并归一化回 Wizard 的 resume/preflight
生命周期，不形成第二套执行入口，也不把 Codex 原生 `/resume` 当作项目任务恢复协议。

## Source Of Truth

```text
<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md
```

宿主调用内部 wrapper 时必须显式绑定 `IMPLEMENTATION_ROOT` 和 `project_slug`；提供
`task_id` 时只允许精确选择；省略时 canonical reader 依次使用经过 identity、expiry 和 root
校验的 active valid lease matching workspace、coherent current workflow/run identity、current branch/worktree match 与 latest valid incomplete
snapshot。禁止扫描其他项目。环境变量、`CODEX_HOME`、`$HOME/.wuyong/task-context` 或其他
外部 root 不得改变该路径。跨项目复制的快照必须因绑定的 canonical root / filesystem
identity / project slug 不匹配而失败。

公开 alias 语法只有 `$wuyong-task-resume [<task_id>]`；用户不提供
`IMPLEMENTATION_ROOT`、`project_slug` 或 wrapper flags。宿主从当前 workspace 推导并
传入这些内部参数。内部 wrapper 只提供 `resume/list/validate`，不提供 `save`、不生成
trusted persistence binding，也不取得 snapshot 写权限。

## Resume Preflight

1. 通过平台安全存储 adapter 从已验证父目录打开唯一 `current-context.md`：POSIX 使用
   `O_NONBLOCK|O_NOFOLLOW` anchored descriptor，Windows 使用拒绝 reparse point 的
   相对 handle；读取前确认打开对象/目录项都指向同一 regular file，读取后再次比较身份
   和 size/mtime/ctime。
2. 校验 schema、完整 Markdown digest、project/task binding、字段上限、secret/raw
   evidence 禁止项与 snapshot 目录唯一性。v4 还必须包含 exact v1 workflow binding、
   admission digest、route/root digest；v3 只允许本次只读恢复，不产生写 authority。
   其中 current v4 顶层 `snapshot.route` 必须与 `managed_workflow.route_id` 精确相等；
   即使 envelope checksum 自洽，不一致也必须 fail closed。legacy v3 不含该 v4 绑定字段，
   继续只读兼容。
3. 若 snapshot 引用 workflow state，则同样通过平台安全存储 adapter 从 canonical 项目
   相对路径
   `codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json`
   重新打开文件；确认大小不超过 16 MiB、是 regular file、不是 symlink/junction/reparse
   point，完成文件 identity revalidation，并对本次读取的 bytes 重算 SHA-256。每次
   resume/list/validate 都重复这一步，不能复用先前 stat/hash；FIFO、device、socket、
   reparse point 或读中替换均拒绝。
4. canonical state 顶层身份校验 `workflow_id`、`run_id`，checkpoint `slice_id` 绑定真实
   `admission_id`，可选 `snapshot_binding` work-unit 投影必须存在于 canonical
   `work_units`；legacy state 才读取历史顶层 `slice_id`。同时将 canonical
   state path/bytes digest 与 v1 workflow binding、v1 admission、v4 snapshot
   绑定核对。任何跨 project/task/route/slice/workflow/run/state namespace 的 replay、
   trusted persistence binding 复用或 bytes 替换都必须 fail closed。
5. 恢复 `revision`、goal、route、scope、done conditions、progress、decisions、
   assumptions、authorization、workspace state、changed files、validation、blockers、
   risks、next actions、collaboration 与 cleaned evidence links。
6. 对照当前 Git/workspace 状态自动 reconciliation：识别正常 commit、branch/worktree 与
   working-tree drift，刷新 Wizard preflight 的内存 baseline，并生成 `execution_status=not_run`
   的受影响验证计划。可解释 drift 不阻断继续；计划实际执行前不得声称验证已刷新。
7. 安全文件身份或业务内容发生无法自动判断的冲突时才停止；普通 shell/test/build/write
   不受 Resume preflight 的二次授权门禁。
8. 自动 inventory 中损坏的无关 entry 隔离为 diagnostics；只要存在唯一有效 dominant
   candidate 就继续。显式 task id 指向损坏 entry 仍 fail closed。workflow/run identity 只有
   both-or-neither 且同时匹配时才参与 dominance。
9. Resume alias 调用 `wizard_resume_preflight_bridge.py`，把 canonical preflight 消费为
   `not_run` 的 executable verification actions 与 revision/digest 绑定的 checkpoint update
   action；在真实执行与 checkpoint 完成前保持 `unverified`。

快照缺失、损坏、CAS 冲突、路径身份变化或安全原语缺失时必须 fail closed。workspace drift
优先自动 reconciliation；只有无法确定应保留哪份内容时才需要用户决定。不得从旧 backup、
history、聊天记录或全局用户目录拼装一个“已恢复”结论。

## Output

恢复摘要至少包含：

- task/project binding 与 snapshot revision/digest；
- 已恢复的目标、进度、授权、改动和下一步；
- workspace drift 与当前 blocker；
- 需要重新执行的 gate 和验证命令；
- raw evidence 未加载、secret 未持久化的声明。

resume/checkpoint 只证明状态可恢复，不证明任务完成。完成判定仍由 Verification Gate
拥有。完成态还必须通过双重 authority：snapshot 的 `status=completed|closed` 必须同时满足
`validation.status=pass`、`validation.completion_decision=completed`、
`validation.pending=[]`、`blockers=[]`，且
`validation.acceptance_matrix[*].status` 全部为 `pass`。workflow runtime 的
`status=closed_done` / `completion_decision=done` 也必须在重新验证的 canonical state
中同时成立；任一 authority 缺失都不能映射为 snapshot 完成词汇。

Resume preflight 是只读链路，不生成 snapshot write binding。只有新的 V9 managed route +
`wuyong-checkpoint-admission/v1` 经 `wuyong-wizard-context-checkpoint/v3` 验证，且
driver 从 canonical state path、安全重读并验证的 state/admission 自动物化
`wuyong-workflow-checkpoint-binding/v1` 后，才能在进程内部取得写 authority。
`--workflow-binding` 仅可作为 exact 一致性审计输入，生产恢复/保存调用方无需手工拼装；
恢复命令、低层 CLI 或旧 snapshot 内容不能自行授权下一次保存。
legacy v3 snapshot 可以 resume/list/validate，但下一次写入必须使用刚取得的 bound
trusted persistence binding，并以 v3 的 revision + 完整 Markdown digest 做 CAS；成功结果升级为 v4。

checkpoint/admission digest 是无密钥 SHA-256，而不是签名、HMAC、nonce 或 freshness
证明。它不能认证能重写全部输入的攻击者，也不承诺单独阻断同一 exact binding 的旧
packet；当前恢复边界依赖 canonical namespace、安全文件读取、fresh route/admission
复验、进程内 trusted persistence binding 与 CAS。外部真实性需要独立可信签名/attestation。
trusted persistence binding 仅约束正常 API 调用并防止意外误用；它不是同进程 tamper-resistant security
capability。任意同进程 Python introspection 或 `object.__setattr__` 位于信任边界内，
可能绕过对象封装。

旧六位 task index、global queue 和 standalone resume 协议已删除；历史数据只能经隔离的
显式迁移工具转换，不能覆盖或冒充上述 project-local snapshot source of truth。
