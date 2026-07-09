# TDD Slice

## Purpose

对一个 vertical slice 使用 red -> green -> refactor -> evidence -> handoff 推进。

## Use When

- 已有单个 slice goal 和 acceptance。
- 需要先写失败测试或验收断言，再做最小实现。
- 需要把 raw evidence 放到 `ARTIFACT_ROOT`，Markdown context 只写 manifest 和 summary。

## Variables

- PROJECT
- IMPLEMENTATION_ROOT
- CONTEXT_ROOT
- ARTIFACT_ROOT
- KNOWLEDGE_ROOT
- SLICE_GOAL
- ACCEPTANCE

## Prompt

使用 `$wuyong-habit-full`、`wizard ???? `wuyong-tdd-slice``、`wizard ???? `wuyong-evidence-guardian``。

项目：`{{PROJECT}}`

路径：

- `IMPLEMENTATION_ROOT={{IMPLEMENTATION_ROOT}}`
- `CONTEXT_ROOT={{CONTEXT_ROOT}}`
- `ARTIFACT_ROOT={{ARTIFACT_ROOT}}`
- `KNOWLEDGE_ROOT={{KNOWLEDGE_ROOT}}`

Slice goal：

```text
{{SLICE_GOAL}}
```

Acceptance：

```text
{{ACCEPTANCE}}
```

允许做：

- 只处理一个 vertical slice。
- 先写失败测试或明确验收断言。
- 做最小实现让测试通过。
- 做必要 refactor，但不扩大范围。
- 运行验证命令并记录输出摘要。
- raw evidence 写入 `ARTIFACT_ROOT`。
- Markdown context 只写 summary、evidence manifest 和 artifact links。

禁止做：

- 不领取下一个 playdown task。
- 不一次性写大量测试再补大量实现。
- 不测试私有实现细节。
- 不把 API smoke 冒充 UI / E2E 验收。
- 不把 partial 写成 pass。
- 不写 raw evidence 到 Markdown-only context。
- 不执行 force push 或任何强推操作。

输出产物：

- TDD slice report。
- RED / GREEN / REFACTOR 摘要。
- Verification commands。
- Evidence manifest 或 artifact links。
- pass / partial / blocked / unverified handoff。

验证方式：

- RED 阶段必须能说明失败原因。
- GREEN 阶段必须有最小实现。
- REFACTOR 阶段不得扩大 scope。
- 所有结论绑定 evidence；不要把 partial 写成 pass。
