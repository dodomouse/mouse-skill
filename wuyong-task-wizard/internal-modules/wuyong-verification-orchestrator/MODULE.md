---
name: wuyong-verification-orchestrator
description: Codex native 完成前验证规则：命令、输出、退出码与结论必须一致。
---

# wuyong-verification-orchestrator

Verification Gate 是唯一 completion authority，默认由 Wuyong/Codex native 规则执行。

## 证据纪律

- 未实际运行验证命令，不得声称通过。
- 未检查命令输出和退出码，不得声称完成。
- 每项 acceptance 映射到 test、lint、typecheck、build、manual、artifact 或 static review 证据。
- 无法验证时明确标记 `unverified`；部分验收有证据时标记 `partial`；真实阻塞标记 `blocked`。
- `waived_by_user` 必须披露范围，不能升级为 pass。
- provider、worker、cache、loop 或 CLI exit 0 都只是 evidence input。

普通任务可使用轻量 acceptance/regression/verification command；复杂协议、迁移、安全或状态机任务使用完整 evidence matrix。raw output 只在需要归档时写 `ARTIFACT_ROOT`。

只有用户显式选择 Superpowers 时才加载 adapter；provider 不得扩大命令、路径、网络、凭据、commit、push 或发布权限。

```bash
bash wuyong-task-wizard/internal-modules/wuyong-verification-orchestrator/scripts/self-test.sh
```
