---
name: wuyong-bugfix-discipline
description: Bugfix 的 Wuyong 治理桥：优先委派 Superpowers systematic-debugging，并保留路径、测试、安全、证据和完成裁决边界。
---

# wuyong-bugfix-discipline

本 module 不再复制通用诊断方法。`wuyong-external-capability-adapter` 优先解析 `superpowers:systematic-debugging`；宿主不可调用、身份不兼容或 provider 缺失时，使用 `wuyong-diagnose-loop` legacy fallback。

## Wuyong 保留职责

- 修复前必须有 runnable Slice Contract、Policy Decision 和 Path Boundary。
- Test Oracle Contract 至少包含 regression case；auth / security / parser 变更还要有 negative cases。
- 触发 auth、permission、session、token、sanitizer、parser、regex、crypto、webhook、OAuth、JWT、RBAC 或 admin 时运行 Security Review Trigger。
- allowed files、`no_touch`、change budget 和 surgical diff 仍由 Wuyong 判定。
- raw logs、截图、trace 和命令输出只写 `ARTIFACT_ROOT`；Markdown context 只保存摘要与链接。
- provider、fallback、测试通过或报告都不能替代 Verification Gate。

## 调用合同

1. 先运行 Wuyong admission；未 `allow` 时 `MethodInvocation.invocation_status=not_started`。
2. 让 adapter 生成 `debugging` MethodInvocation，默认模式为 `external_primary`。
3. 有副作用的修复路径只能执行一次；宿主交接不能开始时才切换 compatibility fallback。
4. provider 不可用时启用 legacy fallback，保留原报告字段。
5. 将诊断、最小 diff、测试和证据交给 Verification Gate。

## 权限边界

provider 和 legacy fallback 都不得扩大读写、网络、凭据、Git 或发布授权；不得隐式 branch、worktree、commit、push，force push 始终禁止。

## 按需读取

- `references/bugfix-routing.md`：Wuyong route 与 fallback。
- `references/surgical-diff-check.md`：最小 diff 审查。
- `templates/bugfix-preflight-template.md`：admission 信息不足时。
- `templates/bugfix-discipline-report-template.md`：结果与 evidence handoff。

## 验证

```bash
bash wuyong-task-wizard/internal-modules/wuyong-bugfix-discipline/scripts/self-test.sh
python3 scripts/run_bugfix_discipline_selftest.py
```
