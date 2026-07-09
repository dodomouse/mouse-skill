# Cluster Flow Dry-Run

## Purpose

运行 v0.4 synthetic dry-run，验证 8 个支撑 skill 的标准文档链路和 evidence 分流规则。

## Use When

- 修改 cluster 支撑 skill 或仓库级 selftest 后。
- 需要证明 dry-run 不依赖真实项目、不写 context、不产生 raw artifact。

## Variables

无。

## Prompt

使用 `$wuyong-habit-lite` 和 `wizard ???? `wuyong-skill-auditor``。

允许做：

- 在 `example-org/aiskill` 仓库根目录运行 deterministic dry-run。
- 检查 required outputs、forbidden patterns、evidence manifest、knowledge proposal 和 task graph。

禁止做：

- 不访问真实项目。
- 不修改 `CONTEXT_ROOT`。
- 不创建真实业务项目任务。
- 不写 raw evidence 到 Markdown-only context。
- 不 commit。
- 不 push。
- 不执行 force push 或任何强推操作。

必须运行：

```bash
python3 scripts/run_cluster_flow_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest
```

输出：

- 两条命令结果。
- dry-run checked files 数量。
- failures、warnings、unverified 项。
- `git status --short`。

不要把 partial 写成 pass。
