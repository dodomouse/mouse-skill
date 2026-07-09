# Execution Flow Dry-Run

## Purpose

运行 v0.9 synthetic execution flow selftest，验证 execution skills 的 deterministic 文档链路。

## Use When

- 需要确认 `operation-guardrails`、`tdd-slice`、`diagnose-loop`、`evidence-guardian`、`knowledge-distiller` 和 `skill-auditor` 的执行期链路。
- 需要本地离线验证，不访问真实项目、不修改真实 context、不产生 raw evidence。

## Variables

无。

## Prompt

使用 `$wuyong-habit-lite` 和 `wizard ???? `wuyong-skill-auditor``。

允许做：

- 只在 `example-org/aiskill` 仓库内运行 deterministic selftest。
- 读取 synthetic fixture。
- 生成临时输出目录。
- 验证 execution flow 输出文档、forbidden patterns 和 context / artifact / knowledge 分流。

禁止做：

- 不访问真实项目。
- 不修改 `CONTEXT_ROOT`。
- 不写 raw evidence 到 Markdown-only context。
- 不执行 force push 或任何强推操作。
- 不 commit，不 push。

必须运行：

```bash
python3 scripts/run_execution_flow_selftest.py
python3 scripts/audit_skill_cluster.py --include-execution-flow-selftest
```

输出：

- 每条命令结果。
- `output_dir`。
- `checked_files`。
- problems / warnings。
- 是否存在 partial、blocked 或 unverified。

不要把 partial 写成 pass。
