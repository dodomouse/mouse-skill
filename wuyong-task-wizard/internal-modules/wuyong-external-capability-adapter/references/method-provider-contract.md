# Method Provider Contract

## 默认状态

```yaml
provider_selection_status: native-primary
provider_id: native-codex
adapter_required: false
method_invocation: null
```

默认路径不得读取 provider manifest、调用 trust validation 或检查 host catalog。

## 显式外部选择

只有明确 Superpowers 请求、具体 `superpowers:*`、`superpowers_enabled=true` 或兼容 modifier 才进入 adapter。可用 provider 必须满足 canonical identity、audited version、receipt/live hash 和 host catalog callability；filesystem presence 只证明 provenance。

新状态：

- `external-selected`：生成 `ready_for_host` 的 MethodInvocation v2；
- `external-unavailable-native-fallback`：不生成副作用调用，native module ready；
- `blocked-by-risk-policy`：Policy 不允许，或用户把 provider 可用性声明为硬前提；
- `not-required`：当前 phase 不需要 provider。

旧 v1 `use-provider|use-fallback|blocked` 和 `external_primary|legacy_fallback` 仍可由 reader 归一化，但新 writer 不再产生这些值。

## Authority

MethodInvocation 的 allowed actions 必须与 Policy Decision 求交集，并始终排除 commit、push、force-push 和 slice 外写入。external provider、adapter、native fallback 都不能取代 Verification Gate 或 Publish Package Gate。
