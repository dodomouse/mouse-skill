# Operation Guardrails

## Purpose

在执行 git / path / shell 操作前做 guardrail decision。

## Use When

- 即将执行写文件、删除、移动、安装、git 或 shell 操作。
- 需要确认 allowed_paths 和 no_touch_paths。
- 需要判断 action 是 allow、block 还是 needs_user_decision。

## Variables

- IMPLEMENTATION_ROOT
- CONTEXT_ROOT
- ARTIFACT_ROOT
- KNOWLEDGE_ROOT
- ACTION_OR_COMMAND
- ALLOWED_PATHS
- NO_TOUCH_PATHS

## Prompt

使用 `$wuyong-habit-lite`、`wizard ???? `wuyong-operation-guardrails``。

路径：

- `IMPLEMENTATION_ROOT={{IMPLEMENTATION_ROOT}}`
- `CONTEXT_ROOT={{CONTEXT_ROOT}}`
- `ARTIFACT_ROOT={{ARTIFACT_ROOT}}`
- `KNOWLEDGE_ROOT={{KNOWLEDGE_ROOT}}`

Action or command：

```text
{{ACTION_OR_COMMAND}}
```

Allowed paths：

```text
{{ALLOWED_PATHS}}
```

No-touch paths：

```text
{{NO_TOUCH_PATHS}}
```

允许做：

- 只读检查 action、scope、git status、branch、remote。
- 判断写操作是否落在 allowed_paths。
- 判断是否触碰 no_touch_paths。
- 输出 guardrail decision：allow / block / needs_user_decision。
- 对 needs_user_decision 生成 decision-request。

禁止做：

- 不执行 force push 或任何强推操作。
- 不执行 hard reset，除非用户明确授权且范围受限。
- 不执行 clean with fdx，除非用户明确授权且先列出影响范围。
- 不执行危险删除。
- 不删除用户数据目录。
- 不修改禁止目录。
- 不把敏感资料写入未授权 GitHub。
- 不把 raw evidence 写入 Markdown-only context。

输出产物：

- guardrail decision。
- risk classification。
- required user confirmation。
- command、scope、evidence 摘要。

验证方式：

- 每个写操作必须映射到 allowed_paths。
- 每个禁止路径必须确认未触碰。
- destructive action 必须先等待用户确认。
- 明确 pass、partial、blocked、unverified；不要把 partial 写成 pass。
