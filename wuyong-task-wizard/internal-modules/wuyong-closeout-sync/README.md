# wuyong-closeout-sync

## 定位

`wuyong-closeout-sync` 是内部默认收尾同步能力。它在 `wuyong-task-wizard` 的任意任务分支最终输出前运行 closeout checkpoint，检查文档、上下文、artifact 和知识提案是否与本轮结果一致。

它不是公开入口，不新增主菜单项；用户仍然只需要使用 `$wuyong-task-wizard`。

## 适用场景

- 健康检查完成后输出 closeout report。
- bug 修复完成后检查 README / AGENTS.md / docs、evidence manifest、handoff 和 knowledge proposal。
- 小任务、TDD slice 或 playdown 阶段完成后检查 context、artifact 和 docs 同步。
- takeover 接管报告完成后检查 handoff、summary、manifest 和 docs proposal。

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

- 由 `wuyong-task-wizard` 在所有分支最终输出前默认调用。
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
