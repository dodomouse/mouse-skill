# Closeout Sync

## Purpose

在持久化 Managed Workflow、publish 或 knowledge route 最终输出前运行内部 closeout checkpoint，盘点 README、AGENTS.md、docs、CONTEXT_ROOT、ARTIFACT_ROOT 和 KNOWLEDGE_ROOT proposal 是否与本轮结果一致。普通 Direct Execution 不加载本 prompt pack。

## Use When

- 持久化 Managed Workflow、playdown、takeover/resume 即将结束。
- publish package 或 knowledge proposal 需要收尾同步。
- 用户明确要求保存 task context 或归档最终交付物。

## Variables

- `PROJECT`
- `IMPLEMENTATION_ROOT`
- `CONTEXT_ROOT`
- `ARTIFACT_ROOT`
- `KNOWLEDGE_ROOT`
- `COMPLETED_WORK`
- `CHANGED_FILES`
- `EVIDENCE_MANIFEST`
- `SYNC_SCOPE`

## Prompt

使用以下内部能力，不要求用户记忆或选择这些名称：

- `$wuyong-habit-lite`
- `wizard ???? `wuyong-closeout-sync``
- `wizard ???? `wuyong-evidence-guardian``
- `wizard ???? `wuyong-knowledge-distiller``
- `wizard ???? `wuyong-knowledge-router``

项目：

```text
{{PROJECT}}
```

路径契约：

```text
IMPLEMENTATION_ROOT={{IMPLEMENTATION_ROOT}}
CONTEXT_ROOT={{CONTEXT_ROOT}}
ARTIFACT_ROOT={{ARTIFACT_ROOT}}
KNOWLEDGE_ROOT={{KNOWLEDGE_ROOT}}
```

本阶段完成内容：

```text
{{COMPLETED_WORK}}
```

变更文件：

```text
{{CHANGED_FILES}}
```

证据 manifest：

```text
{{EVIDENCE_MANIFEST}}
```

同步范围：

```text
{{SYNC_SCOPE}}
```

执行要求：

1. 先盘点 README.md、AGENTS.md、CLAUDE.md、docs/、CONTEXT_ROOT summary/handoff/manifest、ARTIFACT_ROOT artifact links、KNOWLEDGE_ROOT proposal 和 Context Compression Status。
2. 输出 Closeout Sync Report。
3. 输出 Docs Sync Proposal。
4. 不直接写 KNOWLEDGE_ROOT，只生成 knowledge-update-proposal。
5. 不写 raw evidence 到 Markdown context；只写 evidence manifest、compressed observation 或 artifact links。
6. 用户原始 repo-scoped 工程请求已包含的文档修改可直接完成；仓库外、KNOWLEDGE_ROOT promotion 或明显超范围破坏性改写才请求最小确认。
7. 对每个同步目标标记 updated / unchanged / needs-review / blocked。
8. 不新增公开入口，不把 closeout 做成 task wizard 主菜单项，不要求用户选择 closeout-sync 名称。
9. Closeout Sync Report 必须列出 `compression_status`：`not_needed` / `compressed` / `preserved_due_to_error` / `needs_full_output` / `blocked`；如果是 `needs_full_output`，必须链接 raw artifact，不能只依据压缩摘要判 PASS。

只有确实缺少写入授权或存在高风险业务冲突时，才使用最小收尾写入问题；普通已授权工程任务不得固定展示选项。

```text
请选择收尾写入方式：

1. 只输出收尾报告，不写文件
   适合你先人工确认。

2. 同步任务运行记录
   写 CONTEXT_ROOT runtime-output-ledger / run summary / handoff / evidence manifest，更新 ARTIFACT_ROOT artifact-manifest，并生成 KNOWLEDGE_ROOT proposal-only 记录；不直接写 verified knowledge。

3. 生成文档同步 proposal
   不直接改 README / AGENTS.md / docs，只列建议。

4. 允许更新项目 Markdown
   仅在尚未由原始请求授权的 allowed paths 内更新 README / AGENTS.md / docs。
```
