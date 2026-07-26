# Root Storage Layout

本文件只定义持久化 route 使用的项目级 `CONTEXT_ROOT`、项目级 `ARTIFACT_ROOT` 和全局 `KNOWLEDGE_ROOT` 的检测、迁移与初始化规则。普通 Direct Execution 不读取本文件来创建持久化状态。持久化 route 写入前先检查 `README.md`、`AGENTS.md`、existing governance、`project_slug` 和已有 task/run 状态；当前仓库内、符合既有治理的非破坏性项目 root 初始化属于已授权的常规执行，不要求固定编号确认。迁移既有内容、写入仓库外 root、回灌长期知识或跨越其他高风险边界时，才请求相应的最小授权。

## TASK_CONTEXT_ROOT Layout

`TASK_CONTEXT_ROOT` 是全局任务编号 registry 和 resume index。解析顺序：

1. 用户明确提供的 `TASK_CONTEXT_ROOT`。
2. 环境变量 `WUYONG_TASK_CONTEXT_ROOT`。
3. 环境变量 `TASK_CONTEXT_ROOT`。
4. 跨账号共享默认 root：macOS / Linux 使用 `$HOME/.wuyong/task-context`，Windows 使用 `$HOME\.wuyong\task-context`。

未显式指定时，默认 root 不再来自 `CODEX_HOME`，账号切换不得改变任务索引。不要硬编码某个 macOS 用户目录；Windows home fallback 必须能通过 `$env:USERPROFILE` 推导到共享 root。显式指定 `TASK_CONTEXT_ROOT` 或设置 `WUYONG_TASK_CONTEXT_ROOT` 时，该路径默认是父目录；实际任务上下文 root 必须解析为 `<指定目录>/wuyong-context-task/`，避免在项目根目录直接创建 `registry/`、`tasks/` 或补写 root `README.md`。如果显式路径本身已经是 task context root，例如目录名是 `task-context`、`wuyong-task-context`、`wuyong-context-task`、`.task-context`、`.wuyong-task-context`、`.wuyong-context-task`，或目录内已有 `registry/` / `tasks/`，则直接使用该路径。

Windows 使用 `$env:WUYONG_TASK_CONTEXT_ROOT` 作为父目录时解析到 `$env:WUYONG_TASK_CONTEXT_ROOT\wuyong-context-task`；legacy `$env:CODEX_HOME\wuyong-task-context` 只作为 show/doctor 迁移候选或显式 `--scope codex-home` 使用。

全局 `KNOWLEDGE_ROOT` 默认值保存在共享 task context root 下：

```text
<TASK_CONTEXT_ROOT>/config/root-defaults.json
```

`root-defaults.json` 只把 `knowledge_root` 作为 active global default。旧版本写入的 `context_root` / `artifact_root` 只能显示为 `legacy_global_context_root` / `legacy_global_artifact_root`，新任务默认忽略，不能覆盖项目级默认。该配置只保存 root path，不保存任务正文、raw evidence、secret 或项目材料。

新任务默认：

- `CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`
- `ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact`
- `KNOWLEDGE_ROOT` 继续使用 explicit contract、`KNOWLEDGE_ROOT` 环境变量或 global root-defaults

只有 Managed Workflow、resume/takeover、bounded loop 或用户明确要求持久化时，任务正文上下文写入目标才是硬约束：`CONTEXT_ROOT` 必须等于当前工程 `<IMPLEMENTATION_ROOT>/codex_context`。普通 Direct Execution 不创建任务正文上下文。

持久化 route 的 resume / preflight / checkpoint / closeout 中，`CONTEXT_ROOT` / `ARTIFACT_ROOT` 的写入解析固定为当前工程 `IMPLEMENTATION_ROOT` 下的项目级默认，策略标记为 `project-local-only-no-context-artifact-fallback`；`CONTEXT_ROOT` / `ARTIFACT_ROOT` 环境变量、legacy global `context_root` / `artifact_root`、`CODEX_HOME`、`TASK_CONTEXT_ROOT` 或显式外部 context/artifact root 都不能把 wizard 写入目标带离当前工程。低层 helper 仍可显示这些 legacy / explicit 值用于诊断或 standalone compatibility；但一旦进入持久化 wizard 写入路径，若缺少 `IMPLEMENTATION_ROOT` 或解析出的 roots 不是 `<IMPLEMENTATION_ROOT>/codex_context` / `<IMPLEMENTATION_ROOT>/codex_artifact`，必须返回 blocked / needs_user_decision，不得写入外部 context/artifact root。

只有持久化 route 激活时，才通过 deterministic helper 非破坏性创建或更新 `codex_context` / `codex_artifact`。Direct Execution 不调用 helper，也不因这些目录缺失而阻断。不得默认创建 `codex_knowledge`。

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py resolve-runtime-roots \
  --implementation-root <path> \
  --ensure-project-roots \
  --format json
```

`resolve-runtime-roots` 可被 habit-lite/full standalone 和 wizard 复用。`show` 只读，不创建目录；`resolve-runtime-roots --ensure-project-roots` 才创建项目级 root。legacy global context/artifact 只显示为 ignored，不参与新任务默认解析。helper 不分配任务编号，只有 task `create` 才分配 6 位编号；helper 不写 raw evidence、不写 verified knowledge、不创建 `codex_knowledge`。

wizard 需要初始化项目级 root 的完整 layout 时，必须使用 deterministic Python CLI，而不是 prompt-only 规则。该命令是 Root Layout Decision Option 的执行动作，中文说明为“不是新的主菜单项”；它不分配 6 位任务编号，不创建 codex_knowledge，legacy global context/artifact 只显示并对新任务 ignored。

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots \
  --implementation-root <IMPLEMENTATION_ROOT> \
  --project-slug <project_slug> \
  --format json

python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots \
  --implementation-root <IMPLEMENTATION_ROOT> \
  --project-slug <project_slug> \
  --task-id <task_id> \
  --run-id <run_id> \
  --format json
```

写入前仍需 Policy Decision；当前仓库内、原任务已授权的非破坏性初始化可使用隐式 `allow / explicit-user-engineering-request / current-repository-only`，无需固定编号确认。命令返回 ready 前，不得声称 context/artifact ready；返回 blocked / partial 时必须显示 `blocked_reason`。仅当继续需要真实路径决策或新的写入授权时，才提出一个最小问题。

```text
TASK_CONTEXT_ROOT/
  README.md
  AGENTS.md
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

规则：

- `TASK_CONTEXT_ROOT` 只保存全局任务编号、path links、参数快照、resume 摘要、状态、route skill 状态、closeout footer 和 redacted task summary。
- `TASK_CONTEXT_ROOT` 是全局轻量索引，不是项目上下文主体；具体 handoff、run summary、evidence manifest、artifact links、task-kb、closeout sync report 和 knowledge proposal 必须写入项目级 `CONTEXT_ROOT/<project_slug>/tasks/<task_id>/`。
- 持久化 wizard route 中，项目级 `CONTEXT_ROOT` 必须解析为当前工程 `<IMPLEMENTATION_ROOT>/codex_context`；不得把任务正文上下文写入全局 `TASK_CONTEXT_ROOT`、legacy global context root、`CODEX_HOME` 或其他外部 context root。
- `TASK_CONTEXT_ROOT` 不保存 raw logs、截图、trace、terminal transcript、secret、大型二进制证据或未授权项目材料。
- 存在敏感资料、secret、raw evidence 或未授权写入风险时，未确认授权的 `TASK_CONTEXT_ROOT` 只能写 redacted stub、阻塞或降级当前对话输出。
- 任务编号恢复不是公开菜单项；`$wuyong-task-wizard 123456` 直接进入 resume protocol。
- 普通 Direct Execution 不分配 6 位任务号，也不追加 Task Context footer；只有已进入持久化 route 的任务才维护对应 footer 和恢复信息。

## CONTEXT_ROOT Layout

```text
CONTEXT_ROOT/
  README.md
  AGENTS.md
  registry/
    open_tasks.md
    closed_tasks.md
    projects.md
    root-layout.md
  templates/
    README.md
    task/
      README.md
      task-card.template.md
      handoff.template.md
      run-summary.template.md
      decision.template.md
      closeout.template.md
      evidence-manifest.template.md
      artifact-links.template.md
      path-contract.template.md
      runtime-output-sync.template.md
    wizard/
      README.md
      root-layout-decision.template.md
      runtime-output-ledger.template.md
  indexes/
    task-index.md
    artifact-index.md
    evidence-index.md
    knowledge-proposal-index.md
  archived/
    README.md
  legacy/
    legacy-index.md
  <project_slug>/
    README.md
    project-index.md
    project-kb/
      README.md
    tasks/
      <task_id>/
        00-task-card.md
        01-handoff.md
        02-run-summary.md
        04-closeout.md
        runtime-output-ledger.md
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
          <run_id>/
            run-summary.md
            commands.md
            blockers.md
            verification.md
            resume-packet.md
            runtime-output-sync.md
```

规则：

- CONTEXT_ROOT 是 Markdown-only。
- 新任务落到 `<project_slug>/tasks/<task_id>/`。
- `task-kb/` 是任务自己的临时知识库，只保存本任务范围内的事实、假设、决策、术语、源码理解、未解决问题和可复用发现。
- raw evidence 不得写入 CONTEXT_ROOT。
- 如果现有 README / AGENTS 有不同规范，优先遵守现有规范。
- 如果 CONTEXT_ROOT 已经初始化或已有治理规范，必须继续遵守现有规则；不得重新套默认模板，缺口只能生成非破坏性 migration / governance proposal。
- 如需迁移，先生成 migration proposal 并等待用户确认。
- 对已有大量内容的 context，只做兼容式迁移；不搬迁、不删除历史内容。
- 不确认时，继续遵守已有规范，并把 layout_status 标为 needs-review 或 blocked。
- 如果 CONTEXT_ROOT 为空、缺少 README.md / AGENTS.md 或没有任务上下文治理规范，wizard 必须提供 `init-project-runtime-roots` 初始化执行能力。
- 初始化 CONTEXT_ROOT 时必须非破坏性创建 wizard-compatible registry、templates、indexes、project skeleton、task skeleton 和 run skeleton；README.md 必须写明：本 root 是项目级 wizard context root，只存 Markdown 摘要、handoff、run summary、decision、evidence manifest、artifact links、task-kb、runtime-output-ledger、closeout sync report 和 docs / knowledge proposal；raw logs、screenshots、trace、terminal transcript、JSON payload、video 和二进制证据只进入 ARTIFACT_ROOT；task-kb 不是长期知识库，长期知识仍进入全局 KNOWLEDGE_ROOT proposal-first。
- 初始化 CONTEXT_ROOT 不得覆盖已有 README.md / AGENTS.md；已有内容只能新增缺失的 registry / templates / project skeleton，并把 layout_status 标为 initialized 或 needs-review。

## ARTIFACT_ROOT Layout

```text
ARTIFACT_ROOT/
  README.md
  AGENTS.md
  registry/
    projects.md
    artifact-index.md
    root-layout.md
  templates/
    artifact-manifest.template.json
    run-readme.template.md
  <project_slug>/
    README.md
    <task_id>/
      README.md
      <run_id>/
        README.md
        logs/
        screenshots/
        traces/
        result-json/
        raw-output/
        videos/
        generated/
        artifact-manifest.json
```

规则：

- ARTIFACT_ROOT 存 raw evidence。
- 每个 run 必须有 artifact-manifest.json。
- CONTEXT_ROOT 只引用 artifact path / hash / command / conclusion。
- 如果 ARTIFACT_ROOT 为空，可建议初始化。
- 如果已有 README / AGENTS，优先遵守。
- 如果 ARTIFACT_ROOT 已经初始化或已有 artifact 治理规范，必须继续遵守现有规则；不得覆盖 README.md / AGENTS.md，不得删除、搬迁或重组已有 artifact。
- 初始化只新增必要目录、README / AGENTS、registry、templates 和 `project_slug / task_id / run_id` run 目录，不覆盖已有 artifact。
- 如果 ARTIFACT_ROOT 为空、缺少 README.md / AGENTS.md 或没有 artifact 治理规范，wizard 必须提供 `init-project-runtime-roots` 初始化执行能力。
- 初始化 ARTIFACT_ROOT 时必须非破坏性创建 README.md / AGENTS.md、registry、templates、artifact-manifest template 和 run skeleton；README.md 必须写明：本 root 存 raw evidence、logs、screenshots、traces、DOM dumps、terminal transcripts、JSON payloads、videos、generated binaries 和 other raw outputs；每个 run 必须维护 artifact-manifest.json、hash、来源命令、采集时间、关联 CONTEXT_ROOT manifest link 和 retention note；不得保存 secret、token、cookie、password、private_key。
- 初始化 ARTIFACT_ROOT 不得覆盖已有 README.md / AGENTS.md，不得删除或搬迁已有 artifact。

## KNOWLEDGE_ROOT Layout

```text
If README.md or AGENTS.md exists:
  read and follow existing governance.

If no README.md exists:
  offer initialization with default structure:
    README.md
    AGENTS.md
    registry/
      projects.md
      proposals.md
    projects/
      <project_slug>/
        README.md
        project-knowledge-index.md
        00-product/
        10-domain/
        20-source/
        30-testcases/
        40-interfaces/
        50-decisions/
        60-runbooks/
        90-retrospectives/
```

规则：

- KNOWLEDGE_ROOT 不存 task timeline、handoff、run summary、raw evidence。
- 默认只写 knowledge-update-proposal 到 CONTEXT_ROOT。
- 用户确认后，按 KNOWLEDGE_ROOT README / AGENTS 规则回灌长期知识。
- 如果现有知识库有自己的结构，绝不强制迁移。
- 有 `README.md` 或 `AGENTS.md` 时，必须先读并遵守已有规范，不强制 `projects/<project_slug>` 结构。
- 如果 KNOWLEDGE_ROOT 已经初始化或已有长期知识治理规范，必须继续遵守现有规则；不得重新套默认 projects layout，缺口只能生成非破坏性 governance proposal。
- 没有 `README.md`、没有 `AGENTS.md` 或没有长期知识治理规范时，wizard 必须提供初始化执行能力。
- 初始化 KNOWLEDGE_ROOT 时必须非破坏性创建 README.md / AGENTS.md、registry 和 projects 基础结构；README.md 必须写明：长期知识必须区分 verified / assumptions / not-knowledge / review_required，默认 proposal-first，禁止 raw evidence、task timeline、handoff 和 run summary，真实回灌需要用户编号确认。
- 初始化 KNOWLEDGE_ROOT 不得覆盖已有 README.md / AGENTS.md；已有规范存在时只生成 migration / governance proposal。

## Root Layout Decision Policy

- root 已有 README / AGENTS 或治理规则：遵守现有规则，不迁移、不重写默认模板。
- 当前工程内的空目录或无规范项目 root：持久化 route 可执行 `init-project-runtime-roots`，只创建缺失的 wizard-compatible layout；不覆盖已有文件，不创建项目级 `codex_knowledge`，也不要求固定编号确认。
- 已有大量内容且需要结构改造：先生成 migration proposal；实际迁移须获得针对迁移范围的明确授权，不搬迁或删除历史内容。
- 全局 `KNOWLEDGE_ROOT`：保持 proposal-first；真实回灌按其治理规则和用户确认执行。
- root 位于当前工程外、路径不明确或 Policy Decision 为 blocked / needs_user_decision：保持只读，并提出一个最小问题。

这些是内部决策规则，不显示为固定菜单，也不要求用户重新批准已授权的常规项目内初始化。
