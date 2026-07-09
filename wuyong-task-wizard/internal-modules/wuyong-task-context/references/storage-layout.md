# Storage Layout

## TASK_CONTEXT_ROOT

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

- `TASK_CONTEXT_ROOT` 是全局轻量索引，只保存编号、resume、lease、路径链接、config snapshot、closeout footer 和 redacted summary。
- `delete` 是 soft delete：任务目录保留，task-record 状态改为 `deleted`，事件写入 `events.ndjson`，索引写入 `registry/deleted.index.jsonl`；`restore` 从该状态恢复。
- `CONTEXT_ROOT` 是项目级 Markdown 上下文主体，保存 handoff、run summary、evidence manifest、artifact links、task-kb、closeout sync report 和 knowledge proposal。
- `ARTIFACT_ROOT` 保存 raw evidence，例如日志、截图、trace、运行 JSON、录屏和大型生成物。
- `TASK_CONTEXT_ROOT` 不保存 raw evidence，也不承载项目完整上下文内容。
