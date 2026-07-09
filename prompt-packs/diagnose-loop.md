# Diagnose Loop

## Purpose

对失败执行 reproduce -> minimize -> hypothesize -> instrument -> fix -> regress 诊断循环。

## Use When

- 有测试、构建、接口、UI 或 Worker 失败。
- 需要先复现，再修复。
- 需要区分 environment、test-fixture、product-bug、autotest-bug、unknown。

## Variables

- PROJECT
- IMPLEMENTATION_ROOT
- CONTEXT_ROOT
- ARTIFACT_ROOT
- FAILURE_SUMMARY

## Prompt

使用 `$wuyong-habit-full`、`wizard ???? `wuyong-diagnose-loop``、`wizard ???? `wuyong-evidence-guardian``。

项目：`{{PROJECT}}`

路径：

- `IMPLEMENTATION_ROOT={{IMPLEMENTATION_ROOT}}`
- `CONTEXT_ROOT={{CONTEXT_ROOT}}`
- `ARTIFACT_ROOT={{ARTIFACT_ROOT}}`

Failure summary：

```text
{{FAILURE_SUMMARY}}
```

允许做：

- 先复现失败。
- 最小化失败输入。
- 最多提出 3 个假设。
- 为每个假设绑定观测或证据。
- 插桩必须可回收。
- 修复后运行回归。
- raw evidence 写入 `ARTIFACT_ROOT`。

禁止做：

- 不复现不修复。
- 不靠猜测改代码。
- 不留下无关调试输出。
- 不把环境阻塞写成代码修复成功。
- 不把 partial 写成 pass。
- 不写 raw evidence 到 Markdown-only context。
- 不执行 force push 或任何强推操作。

输出产物：

- diagnosis report。
- reproduction command 和 minimal case。
- classification、hypotheses、observations、fix、regression。
- evidence manifest 或 artifact links。

验证方式：

- 复现和回归命令必须写明。
- failure classification 必须明确。
- 证据不足时标记 blocked 或 unverified；不要把 partial 写成 pass。
