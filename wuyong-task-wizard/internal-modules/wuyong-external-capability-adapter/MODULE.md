---
name: wuyong-external-capability-adapter
description: 仅在用户显式选择外部方法 provider 时校验 identity/trust，生成 provider-neutral MethodInvocation，并提供 native Codex fallback。
---

# wuyong-external-capability-adapter

本 module 是可选 provider adapter，不是默认方法路径或公开入口。

## 激活边界

- 默认 `native-primary`：不读取 provider manifest，不检查 host catalog/trust，不生成 MethodInvocation。
- 只有用户明确“使用 Superpowers”、调用 `superpowers:*`、设置 `superpowers_enabled=true` 或兼容 modifier 明确选择时才加载。
- provider 在磁盘存在、已安装或位于 trust allowlist，均不能自动触发使用。

## 决策状态

```text
native-primary
external-selected
external-unavailable-native-fallback
not-required
blocked-by-risk-policy
```

显式 provider 不可用、版本不兼容、trust/receipt/live hash/host catalog 校验失败时，默认输出简短 fallback 说明并继续 native Codex。只有用户明确要求“必须使用，否则不要继续”时使用 `blocked-by-risk-policy`。

## MethodInvocation

新写入使用 provider-neutral schema v2；旧 v1 `external_primary|legacy_fallback` artifact 继续可读。调用记录绑定 provider、phase、canonical observation、receipt/install kind、live hash、权限包和 execution claim。

provider output 只作为 evidence input，不能扩大 Policy Decision、Path Boundary、Test Oracle、Runtime Observation、Git、网络、凭据、commit、push 或 publish 权限。最终完成仍由 Wuyong Verification Gate 决定。

## 禁止

- 不自行安装、升级、覆盖或执行第三方 provider。
- 不把文件存在写成 `used`。
- 不让 external 与 fallback 对同一副作用动作重复执行。
- 不把 provider 或 adapter 声明为 completion authority。

## 验证

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-external-capability-adapter/scripts/self-test.py
python3 test/test_external_method_adapter.py
```
