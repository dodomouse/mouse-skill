# Bugfix Discipline

## Purpose

约束 bugfix Worker 先确认 bug、复现、路径、允许修改范围和验收，再进入最小修复闭环。

## Use When

- 已有 bug summary，需要一个不会直接改代码的修复启动 prompt。
- 需要先复现再修复，不能复现时必须标记 blocked 或 unverified。
- 需要防止越界修改、drive-by refactor、证据不足和 partial 冒充 pass。

## Variables

- PROJECT
- BUG_SUMMARY
- IMPLEMENTATION_ROOT
- CONTEXT_ROOT
- ARTIFACT_ROOT
- KNOWLEDGE_ROOT
- KNOWN_REPRODUCTION
- ALLOWED_PATHS
- NO_TOUCH_PATHS
- ACCEPTANCE

## Prompt

使用 `$wuyong-habit-full`、`wizard ???? `wuyong-bugfix-discipline``、`wizard ???? `wuyong-operation-guardrails``、`wizard ???? `wuyong-diagnose-loop``、`wizard ???? `wuyong-tdd-slice``、`wizard ???? `wuyong-evidence-guardian``。

项目：`{{PROJECT}}`

路径：

- `IMPLEMENTATION_ROOT={{IMPLEMENTATION_ROOT}}`
- `CONTEXT_ROOT={{CONTEXT_ROOT}}`
- `ARTIFACT_ROOT={{ARTIFACT_ROOT}}`
- `KNOWLEDGE_ROOT={{KNOWLEDGE_ROOT}}`

Bug summary：

```text
{{BUG_SUMMARY}}
```

Known reproduction：

```text
{{KNOWN_REPRODUCTION}}
```

允许修改范围：

```text
{{ALLOWED_PATHS}}
```

禁止触碰范围：

```text
{{NO_TOUCH_PATHS}}
```

Acceptance：

```text
{{ACCEPTANCE}}
```

启动前必须先确认：

- 不要直接改代码。
- 先确认 bug、复现方式、相关路径、允许修改范围、禁止触碰范围和验收标准。
- 如果 `KNOWN_REPRODUCTION` 不足，先提出最小补充问题或只读调查计划。
- 先用 `wizard ???? `wuyong-operation-guardrails`` 判断操作是否在 `ALLOWED_PATHS` 内且不触碰 `NO_TOUCH_PATHS`。
- 不要写真实路径、secret、客户资料或敏感资料；需要示例时使用 synthetic placeholder。

修复纪律：

- 能复现才修。
- 不能复现时标记 blocked 或 unverified，并说明缺失的复现条件或证据。
- 先写失败测试或验收断言，再做最小修改。
- 修改必须绑定到已复现的问题和 `ACCEPTANCE`。
- 不做 drive-by refactor。
- 不扩大路径范围，不领取无关任务，不修旁路问题。
- 不把 API smoke 冒充 UI、E2E 或端到端验收。
- 不把 partial 写成 pass。

允许做：

- 只读扫描 `IMPLEMENTATION_ROOT`、`CONTEXT_ROOT` 和已有 evidence。
- 复现 bug，并把命令、输入、输出摘要和证据写入 `ARTIFACT_ROOT`。
- 最多提出 3 个候选原因，每个原因必须绑定观测证据。
- 在允许范围内写一个失败测试、回归测试或可执行验收断言。
- 进行最小代码修改并运行回归验证。
- Markdown context 只写 summary、decision、evidence manifest 和 artifact links。

禁止做：

- 不复现就直接修。
- 不靠猜测改代码。
- 不修改 `NO_TOUCH_PATHS`。
- 不越过 `ALLOWED_PATHS`。
- 不做无关格式化、重命名、依赖升级或架构调整。
- 不清理、覆盖或回滚别人改动。
- 不把环境阻塞、权限缺失或证据不足写成修复成功。
- 不把 raw evidence 写到 Markdown-only context。
- 不执行任何强推、破坏性 reset 或大范围清理操作。

输出产物：

- bugfix discipline report。
- confirmed bug、reproduction command、minimal failing case 或 blocked/unverified reason。
- guardrails decision：allowed paths、no-touch paths、planned edits。
- RED 或 acceptance assertion 摘要。
- fix summary，限定到最小修改。
- verification commands 和结果。
- evidence manifest 或 artifact links。
- pass / partial / blocked / unverified handoff。

验证方式：

- 复现和回归命令必须写明。
- RED 或验收断言必须先于修复说明。
- 修复后必须运行与 `ACCEPTANCE` 对应的验证。
- 证据不足时标记 blocked 或 unverified；不要把 partial 写成 pass。
