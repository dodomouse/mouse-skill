---
name: wuyong-diagnose-loop
description: Codex native 诊断规则：稳定复现、收集证据、定位根因并控制未知副作用。
---

# wuyong-diagnose-loop

默认由 Codex native 能力直接执行诊断，不依赖外部方法 provider。

## 精简诊断循环

1. 稳定复现并固定输入、环境、预期与实际结果。
2. 收集证据，优先使用最小只读 observation。
3. 建立可证伪假设，逐项缩小故障边界并定位根因。
4. 使用 failure classification 区分 `environment`、`test-fixture`、`product-bug`、`autotest-bug` 与 `unknown`。
5. 选择最小验证实验；未知副作用标记 `unknown_outcome`，核对状态后再重试。
6. 把根因、修复约束和回归入口交给 bugfix/verification。

Runtime Observation Contract 只在 runtime claim、受控日志/网络/进程观察或高风险诊断时物化。raw evidence 仅在需要归档时写 `ARTIFACT_ROOT`。

只有用户显式选择 Superpowers 时才加载 adapter；provider 不得扩大路径、网络、凭据、commit、push 或发布权限。Diagnosis summary 不能替代 Verification Gate。

```bash
bash wuyong-task-wizard/internal-modules/wuyong-diagnose-loop/scripts/self-test.sh
```
