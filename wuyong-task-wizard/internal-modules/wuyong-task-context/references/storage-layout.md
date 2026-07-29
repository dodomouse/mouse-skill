# Storage Layout

## Canonical Managed Snapshot

新 Managed Workflow 只有在 Workflow Admission 返回
`contract-required|full-runtime`、`task_persistence_required=true` 且 Path/Policy
允许写入后，才创建：

```text
<IMPLEMENTATION_ROOT>/
  codex_context/
    <project_slug>/
      tasks/
        <task_id>/
          snapshot/
            current-context.md
```

`snapshot/` 是 task namespace 内的专属快照子目录。每个任务只保留一份
`current-context.md`；不保留 backup/history，不把临时文件当恢复候选。首次保存使用
exclusive create，更新必须携带最近 `revision` 和完整 Markdown `digest` 做 CAS，并在
同目录 flush/fsync、完整回读校验后原子替换。

该路径只由显式 `IMPLEMENTATION_ROOT`、`project_slug` 和 `task_id` 决定；不得 fallback
到 `$HOME`、`CODEX_HOME`、`TASK_CONTEXT_ROOT`、`CONTEXT_ROOT` 环境覆盖或其他项目。
Direct/non-managed 与 `control-only` 是成功 no-op，不创建这个目录。blocked admission
或 `route-not-ok` 是失败且零写，也不创建这个目录。

目录存在或 payload 合法不等于写入授权。只有 Wizard V9 managed route packet 与
bridge 生成的 `wuyong-checkpoint-admission/v1`，以及 checkpoint driver
`wuyong-wizard-context-checkpoint/v3` 从 canonical state path、安全重读并验证的
state/admission 自动物化并校验的 exact `wuyong-workflow-checkpoint-binding/v1`，才能产生
`ManagedCheckpointAuthorization`，才能让
`save_snapshot(..., authorization=receipt)` 创建或替换 `current-context.md`。receipt
是绑定 project/task/root/route/admission/workflow/run/slice/status/state digest 的
进程内 API marker，CLI/JSON 不能携带或持久化；缺少/非工厂 receipt、non-managed
snapshot 或任一绑定不一致时必须拒绝。
`--workflow-binding` 仅为可选 exact 一致性审计输入；若提供则必须匹配 driver 派生
binding，生产调用方无需手工构造。
该 marker 只是 fail-closed API discipline / accidental-misuse guard，不是同进程
tamper-resistant security capability；任意同进程 Python introspection 或
`object.__setattr__` 位于信任边界内，可能绕过对象封装。

新保存的 control envelope 固定为 `wuyong-project-task-context/v4`，其
`managed_workflow` 保存 binding/admission/route/root/state 关联字段。legacy v3 只允许
resume/list/validate；v3→v4 迁移必须取得新的 v1 admission、driver 自动物化的 binding
与 v3 receipt，并对已读取 v3 的 revision + 完整 Markdown digest 做 CAS。无 receipt 的
direct save、旧 CLI 或覆盖式迁移都不允许。

`codex_context` 仅保存 bounded Markdown summary 与清理后的 artifact links。raw logs、
terminal transcript、trace、截图、完整 JSON dump、二进制与 secret 必须拒绝或写入
`ARTIFACT_ROOT`；它们不能嵌入 `current-context.md`。

安全 save/resume/list/validate 使用平台等价的 fail-closed adapter。POSIX 需要
`dir_fd`、`O_NONBLOCK|O_NOFOLLOW`、directory `flock` 与 inode revalidation；Windows
需要 verified-parent handle 相对打开、reparse point 拒绝、拒绝
`FILE_SHARE_DELETE` 的祖先句柄、named mutex 与 handle-based atomic rename。缺少对应
安全原语时不得改用 check-then-open 或用户目录 fallback。current snapshot 与 workflow
state 的读取在两个平台都要于读取前后核对 regular-file 类型、目录项/打开对象 identity
及 size/mtime/ctime。

## Canonical Workflow State

Managed snapshot 引用的 workflow state 必须位于：

```text
<IMPLEMENTATION_ROOT>/
  codex_artifact/
    aiskill-runtime/
      runs/
        <run_id>/
          workflows/
            <workflow_id>/
              workflow-state.json
```

其 canonical 项目相对路径是
`codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json`。
每次 resume/list/validate 都必须重新打开并复验：文件不超过 16 MiB、是 regular file、
不是 symlink、读取前后 inode identity 一致，并对本次读取的 bytes 重算 SHA-256。
workflow state JSON 顶层校验 `workflow_id`、`run_id`、`slice_id`；canonical path 与
重新读取 bytes 的 digest 还必须匹配 v1 workflow binding、v1 admission、v4 snapshot
及 receipt。由此跨 project/task/route/slice/workflow/run/state namespace 的重放或替换
会在 snapshot 写入前失败且零持久化。

这些 digest 是 domain-separated、无密钥 SHA-256，提供一致性/完整性关联但不是数字
签名、HMAC、nonce 或 freshness 证明。它不能认证可整体改写输入并重算 digest 的主体，
也不能仅凭 hash 阻止同一 exact binding 内的旧 packet；当前边界还依赖 canonical
namespace、anchored descriptor/inode revalidation、进程内 receipt 和 bound CAS。
需要外部攻击者真实性保证时必须另加可信签名/attestation。

workflow runtime 的 terminal 词汇 `status=closed_done` /
`completion_decision=done` 不是 snapshot 字段的直接等值。完成态实行双重 authority：
只有 workflow state 同时满足这两个 terminal 字段，且 snapshot 同时满足
`validation.status=pass`、`validation.completion_decision=completed`、
`validation.pending=[]`、`blockers=[]` 且 acceptance matrix 全部为 `pass` 时，才可将
受检 runtime terminal state 映射为 snapshot 的 `status=completed|closed`。

## Legacy TASK_CONTEXT_ROOT

以下布局只保留给显式 legacy compatibility。它不是新 Managed Workflow 的默认 source
of truth，也不能覆盖 canonical Managed snapshot。

Root 解析规则：

- 未显式指定时，默认 root 是跨账号共享的 `$HOME/.wuyong/task-context`。
- 实际解析优先级是 `--root`、`WUYONG_TASK_CONTEXT_ROOT`、`TASK_CONTEXT_ROOT`、`$HOME/.wuyong/task-context`。`CODEX_HOME/wuyong-task-context` 只作为 legacy 候选或显式 `--scope codex-home` 使用，账号切换不得改变默认任务索引。
- 显式指定 `TASK_CONTEXT_ROOT` 或 `WUYONG_TASK_CONTEXT_ROOT` 时，该路径默认是父目录，实际 root 是 `<指定目录>/wuyong-context-task/`。
- 如果显式路径本身已经是 task context root，例如目录名为 `wuyong-task-context`、`wuyong-context-task`、`.wuyong-task-context`、`.wuyong-context-task`，或目录内已有 `registry/` / `tasks/`，则直接使用该路径。

```text
TASK_CONTEXT_ROOT/
  README.md
  AGENTS.md
  self-improving/
    memory.md
    corrections.md
    errors.md
    feature-requests.md
    reflections.md
    index.md
    projects/
    domains/
    archive/
  registry/
    next-task-no.json
    tasks.index.jsonl
    active-leases.json
    archived.index.jsonl
    deleted.index.jsonl
  tasks/
    123456/
      task-record.json
      task-card.md
      resume-card.md
      latest-run.json
      config-snapshot.json
      context-links.json
      knowledge-links.json
      events.ndjson
      lease.json
      runs/
        run-20260504-153012-jst/
          run-record.json
          resume-summary.md
          checkpoint.md
          closeout-footer.md
          loaded-files.json
```

Codex 全局 root 默认配置不属于具体任务，位置为：

```text
<TASK_CONTEXT_ROOT>/config/root-defaults.json
```

该文件只把 `KNOWLEDGE_ROOT` 作为 active global default。旧版本写入的 `context_root` / `artifact_root` 只能作为 `legacy_global_context_root` / `legacy_global_artifact_root` 显示，新任务默认忽略，不能覆盖项目级默认。

新任务默认：

- `CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`
- `ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact`
- `KNOWLEDGE_ROOT` 来自 explicit contract、`KNOWLEDGE_ROOT` 环境变量或 global root-defaults

`resolve-runtime-roots` 是 habit-lite/full standalone 和 wizard 复用的确定性 helper：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py resolve-runtime-roots \
  --implementation-root <path> \
  --ensure-project-roots \
  --format json
```

`show` 只读，不创建目录；`resolve-runtime-roots --ensure-project-roots` 才创建项目级 `codex_context` / `codex_artifact` 和缺失的最小 README.md / AGENTS.md。helper 不分配任务编号，不写 raw evidence，不写 verified knowledge，不创建 `codex_knowledge`。legacy global context/artifact 只显示为 ignored，不参与新任务默认解析。

`show` 无任务编号时不会初始化或写入目录，只展示当前运行环境的 root 解析结果：

- `TASK_CONTEXT_ROOT` 来自 `--root`、`WUYONG_TASK_CONTEXT_ROOT`、`TASK_CONTEXT_ROOT` 或 `$HOME/.wuyong/task-context` 共享默认值；legacy `CODEX_HOME/wuyong-task-context` 只在 show/doctor 中提示可迁移。
- `IMPLEMENTATION_ROOT` 来自 `IMPLEMENTATION_ROOT` 环境变量；未设置时使用当前工作目录。
- `CONTEXT_ROOT` / `ARTIFACT_ROOT` 优先显示同名环境变量；未设置且 `IMPLEMENTATION_ROOT` 已知时显示项目级默认目录。`KNOWLEDGE_ROOT` 优先显示环境变量；未设置时显示 `root-defaults.json` 中的全局默认值。

## Self-Improving Memory Root

`TASK_CONTEXT_ROOT/self-improving/` 是默认 self-improving memory root，由 `wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py` 初始化和写入。task-context 只在 preflight / resume 中只读摘要，不直接改写 HOT / WARM / COLD。

- HOT：`memory.md`，每次任务开始默认加载，建议不超过 100 行。
- WARM：`projects/<project>.md`、`domains/<domain>.md`，根据 project / route / domain 关键词按需加载。
- COLD：`archive/`，默认不加载，只有追溯问题或维护降级时读取。

`resume_load_plan.forbidden_loads` 必须包含 self-improving COLD archive，避免恢复上下文时一次性加载全部历史。

## CONTEXT_ROOT Task Context

```text
CONTEXT_ROOT/
  <project_slug>/
    tasks/
      task-123456/
        snapshot/
          current-context.md
        00-task-card.md
        01-handoff.md
        02-run-summary.md
        03-decision-*.md
        04-closeout.md
        path-contract.md
        evidence-manifest.md
        artifact-links.md
        knowledge-update-proposal.md
        docs-sync-proposal.md
        closeout-sync-report.md
        task-kb/
          README.md
          facts.md
          assumptions.md
          decisions.md
          code-map.md
          glossary.md
          open-questions.md
          reusable-findings.md
          correction-notes.md
        runs/
          run-20260504-153012-jst/
            run-summary.md
            commands.md
            blockers.md
            verification.md
            resume-packet.md
```

职责分层：

- `snapshot/current-context.md` 是新 Managed Workflow 的唯一当前恢复快照；其余
  project task 文档是可选的治理/报告产物，不得与它并列成多个恢复 source of truth。
- `TASK_CONTEXT_ROOT` 是 legacy 全局轻量索引，只保存编号、resume、lease、路径链接、config snapshot、closeout footer 和 redacted summary。
- `delete` 是 soft delete：任务目录保留，task-record 状态改为 `deleted`，事件写入 `events.ndjson`，索引写入 `registry/deleted.index.jsonl`；`restore` 从该状态恢复。
- `CONTEXT_ROOT` 是项目级 Markdown 上下文主体，保存 handoff、run summary、evidence manifest、artifact links、task-kb、closeout sync report 和 knowledge proposal。
- `ARTIFACT_ROOT` 保存 raw evidence，例如日志、截图、trace、运行 JSON、录屏和大型生成物。
- `TASK_CONTEXT_ROOT` 不保存 raw evidence，也不承载项目完整上下文内容。
