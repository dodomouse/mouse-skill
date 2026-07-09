---
name: wuyong-bugfix-discipline
description: 当用户需要修复 bug 时使用；通过澄清假设、先复现、最小化失败、外科手术式修改、避免过度设计、测试优先和证据闭环，把 bug 修复路由到 diagnose-loop、tdd-slice、operation-guardrails、evidence-guardian 和 knowledge-distiller。
---

# wuyong-bugfix-discipline

`wuyong-bugfix-discipline` 是 bug 修复纪律入口：先澄清、先复现、先定义成功，再把修复路由到合适的 Wuyong 执行 skill。

## 优先入口

- 原则：`references/bugfix-principles.md`
- 路由：`references/bugfix-routing.md`
- Surgical diff 检查：`references/surgical-diff-check.md`
- 预检模板：`templates/bugfix-preflight-template.md`
- 报告模板：`templates/bugfix-discipline-report-template.md`
- 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`

## 核心约束

- 这是 bug 修复纪律入口，不是直接执行器。
- 不确定时先问，不默默假设。
- 必须先复现 bug；不能复现时标记 blocked 或 unverified。
- 修 bug 前必须定义 success criteria。
- 修 bug 前必须通过 Test Oracle Contract：至少定义 regression case；如果 bug 涉及 auth / parser / security，还要定义 negative cases。
- 变更触及 auth、permission、session、token、sanitizer、parser、regex、crypto、webhook、OAuth、JWT、RBAC 或 admin 时，必须运行 Security Review Trigger；review 未解决前不能 claim pass。
- 优先写失败测试或等价验收断言。
- 只做最小必要修改。
- 不做未请求功能。
- 不做 speculative abstraction。
- 不顺手重构。
- 不修改无关注释、格式或相邻代码。
- 只清理本次修改造成的 orphan。
- 每一行 diff 都必须能追溯到 bug。
- 修复后必须运行回归验证。
- raw evidence 写 ARTIFACT_ROOT。
- Markdown context 只写 summary、manifest、artifact links。
- partial / blocked / unverified 不能写成 pass。

## 标准流程

1. Bug Intake：收集现象、复现步骤、环境、日志、截图、失败测试。
2. Assumption Check：列出假设和歧义，必要时问用户。
3. Reproduce：先复现失败。
4. Minimize：最小化失败输入。
5. Guardrails：检查 allowed_paths / no_touch_paths / risky commands。
6. Test Oracle Contract：实现前定义 acceptance、edge、negative 和 regression oracle；缺失时 `incomplete` / `blocked`。
7. RED：写失败测试或验收断言。
8. GREEN：做最小修改。
9. Surgical Diff Check：确认没有无关修改，并运行 Security Review Trigger。
10. Regression：运行相关回归验证。
11. Evidence：生成 evidence manifest / artifact links。
12. Distill：生成 knowledge-update-proposal 候选。
13. Handoff：输出 pass / partial / blocked / unverified。

## 按需读取

- `references/bugfix-principles.md`：需要解释 Think Before Coding、Simplicity First、Surgical Changes、Goal-Driven Execution 时读取。
- `references/bugfix-routing.md`：需要把 bug 分流到 task wizard、diagnose loop、TDD slice、guardrails、evidence 或 knowledge distiller 时读取。
- `references/surgical-diff-check.md`：修复后做 surgical diff 审查时读取。
- `templates/bugfix-preflight-template.md`：信息不足、范围不清或风险未确认时使用。
- `templates/bugfix-discipline-report-template.md`：需要输出完整修复纪律报告时使用。

## 交付与验证

最终交付必须包含 bug summary、assumptions、clarifying questions、reproduction、minimal failure、success criteria、guardrails、RED、GREEN、surgical diff、regression、evidence、result、knowledge proposal 和 next action。

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-bugfix-discipline/scripts/self-test.sh
python3 scripts/run_bugfix_discipline_selftest.py
```
