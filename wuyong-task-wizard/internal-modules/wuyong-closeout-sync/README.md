# wuyong-closeout-sync

## 定位

`wuyong-closeout-sync` 是持久化 Managed Workflow、resume、publish 或显式 knowledge sync 路径的内部收尾同步能力。普通 Direct Execution 不加载它，也不要求 closeout artifact。

它不是公开入口，不新增主菜单项；用户仍然只需要使用 `$wuyong-task-wizard`。

## 适用场景

- 持久化 Managed Workflow 收尾时检查 context、artifact 和 docs 同步。
- resume 路径结束时检查 handoff、summary、manifest 和 docs proposal。
- publish 前检查提交包边界、Verification Gate 与 Human Ownership Gate。
- 用户显式要求 knowledge sync 时生成 proposal-first 的知识同步结果。

## 不适用场景

- 绕过用户确认直接写 KNOWLEDGE_ROOT。
- 把 raw evidence 写入 Markdown-only context。
- 删除或大幅改写文档且没有列出影响范围和等待用户确认。
- 把敏感资料写入未授权 GitHub、未授权 context 或未授权知识库。

## 输入

- `COMPLETED_WORK`
- `CHANGED_FILES`
- `EVIDENCE_MANIFEST`
- `IMPLEMENTATION_ROOT`
- `CONTEXT_ROOT`
- `ARTIFACT_ROOT`
- `KNOWLEDGE_ROOT`
- `SYNC_SCOPE`

## 输出

- Closeout Sync Report。
- Docs Sync Proposal。
- README / AGENTS.md / docs / CONTEXT_ROOT / ARTIFACT_ROOT / KNOWLEDGE_ROOT proposal 的状态。
- `updated` / `unchanged` / `needs-review` / `blocked` 分类。
- `compression_status`：`not_needed` / `compressed` / `preserved_due_to_error` / `needs_full_output` / `blocked`。
- Context Intelligence Closeout：Compression Summary、Shared Memory Summary、Evidence Compression Gate、Recall Status、Correction Proposals 和 Completion Decision；只读 shared-memory metadata，不读取 raw artifact body，并列出本次新增 correction proposal、是否建议写入项目 `AGENTS.md` / 某个 skill 的 `SKILL.md`、是否建议新增 CompressionRule、是否建议调整 context-budgeter 策略。
- 需要真实写入时的中文编号确认选项。

## 与其他 wuyong skill 的关系

- 仅由 `wuyong-task-wizard` 在 Managed Workflow、resume、publish 或显式 knowledge sync 路径按需调用。
- 配合 `wuyong-evidence-guardian` 确保 raw evidence 只进入 ARTIFACT_ROOT 或 artifact links。
- 配合 observational context compression 检查 raw artifact 是否保留、CONTEXT_ROOT 是否只写 compressed Markdown。
- 配合 `wuyong-correction-memory` 汇总 context correction proposal；真实写入 `AGENTS.md` / `SKILL.md` 前必须用户确认。
- 配合 `wuyong-knowledge-distiller` 生成 knowledge-update-proposal。
- 配合 `wuyong-knowledge-router` 判断长期知识写入是否允许。

## 安装

macOS：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-closeout-sync/scripts/install.sh
```

Windows 11 PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File .\wuyong-closeout-sync\scripts\install.ps1
```

## 自检

macOS：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-closeout-sync/scripts/self-test.sh
python3 scripts/run_closeout_sync_selftest.py
```

Windows 11 PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File .\wuyong-closeout-sync\scripts\self-test.ps1
py -3 scripts\run_closeout_sync_selftest.py
```
