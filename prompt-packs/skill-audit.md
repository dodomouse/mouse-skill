# Skill Audit

## Purpose

审计本地 skill 集群或外部 skill，确认版本、结构、no-vendor、flow dry-run 和 self-test 状态。

## Use When

- 新增或修改 `wuyong-*` skill 后。
- 更新 prompt pack、selftest 或审计脚本后。
- 审计外部 skill 的采用建议但不复制源码时。

## Variables

无。

## Prompt

使用 `$wuyong-habit-lite`、`wizard ???? `wuyong-skill-auditor``。

允许做：

- 审计本地 `wuyong-*` skill 结构。
- 审计 `wuyong-skill-versions.md` 与 `VERSION` 一致性。
- 审计 prompt pack 和 flow selftest。
- 对外部 skill 只记录来源、风险和采用建议，不复制源码。

禁止做：

- 不新增非 `wuyong-*` skill 目录。
- 不 vendor 第三方源码。
- 不修改业务代码。
- 不写 raw evidence 到 Markdown-only context。
- 不自动 commit。
- 不自动 push。
- 不执行 force push 或任何强推操作。

必须运行：

```bash
python3 scripts/run_all_checks.py
python3 scripts/run_all_checks.py --include-install
python3 scripts/run_all_checks.py --format json --summary-only
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/audit_skill_cluster.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest
find . -path './wuyong-*/scripts/self-test.sh' -print -exec bash {} \;
```

`run_all_checks.py` 是本地一键健康检查入口。
CI 使用 `run_all_checks.py --include-install`。

建议额外运行：

```bash
python3 scripts/run_prompt_pack_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest
python3 scripts/audit_skill_cluster.py --include-all-checks
```

输出：

- 审计范围。
- 问题表。
- 证据路径。
- pass、partial、blocked、unverified 状态。
- `git status --short`。

不要把 partial 写成 pass。
