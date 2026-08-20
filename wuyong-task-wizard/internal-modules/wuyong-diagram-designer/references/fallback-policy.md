# Deterministic Fallback Policy

Archify 是默认且唯一 primary Diagram Engine。legacy renderer 只为兼容既有调用保留，不能与 Archify 随机竞争，也不能用来掩盖 engine failure。

## 判定顺序

1. 校验 request contract。
2. 计算 diagram type mapping class、semantic loss 和 required capabilities。
3. 检测 Archify executable、可信版本和能力。
4. 若前置条件满足，选择 Archify 并开始 invocation；此后该请求锁定为 Archify。
5. 只有 invocation 前的 eligible reason 才进入 fallback eligibility 检查。
6. request policy 与 legacy capability 都允许时选择 legacy；否则返回原始 fail-closed status。

## Eligible reason

| 前置事实 | 原始状态 | 可否考虑 legacy |
| --- | --- | --- |
| mapping class C，Archify 不支持 type | `CAPABILITY_UNSUPPORTED` | 可以 |
| mapping class B 且 request 拒绝 semantic loss | `CAPABILITY_UNSUPPORTED` | 可以 |
| executable 不存在 | `UNAVAILABLE` | 可以 |
| 可信版本不在兼容矩阵 | `VERSION_UNSUPPORTED` | 可以 |
| 已知版本缺少请求所需 command/type/capability | `CAPABILITY_UNSUPPORTED` | 可以 |
| invalid JSON receipt | `INVOCATION_FAILED` | 不可以 |
| timeout、spawn/crash、non-zero unexpected exit | `INVOCATION_FAILED` | 不可以 |
| schema/diagram validation failed | `VALIDATION_FAILED` | 不可以 |
| delivery/artifact/digest failed | `DELIVERY_FAILED` | 不可以 |
| visual-check failed/skipped/unavailable | `VISUAL_CHECK_FAILED` | 不可以 |
| compare failed | `COMPARISON_FAILED` | 不可以 |
| semantic patch failed | `PATCH_FAILED` | 不可以 |

## Policy gate

eligible 不等于允许。必须同时满足：

```text
backend_policy.mode == archify_preferred
backend_policy.legacy_fallback == allow
legacy backend supports requested diagram kind
legacy backend supports every required capability
```

`archify_required` 或 `legacy_fallback=deny` 永不 fallback。若 operation 要求真实 `visual-check`、`compare`、engine export 或其他 legacy 不具备的能力，fallback 必须 `ineligible`，不能通过降级要求换取 SUCCESS。

现有 legacy CLI 只拥有显式的 `legacy_basic` validation/render profile，不实现 Archify 的
`standard` 或 `showcase` composition profile。legacy backend 仅在 request 明确
`quality=legacy_basic` 时 eligible；`standard`/`showcase` 请求不得静默降级，fallback 必须
`ineligible`。反向同样成立：Archify backend 不接受 `legacy_basic`。

选中 legacy 时必须在 `compatibility.warnings` 明确记录
`legacy_basic provides only legacy validation and is not an Archify standard/showcase profile`，engine
evidence 只证明 `legacy_basic`。`semantic_loss` 仍只控制 diagram type mapping，不控制 quality。

## Result 语义

- 未需要 fallback：`fallback.decision=not_needed`。
- eligible 且全部 gate 通过：`selected`，保留 `original_status` 和 `reason_code`，`backend.selected=legacy`。
- request policy 禁止：`denied`。
- legacy 缺少必需能力：`ineligible`。
- legacy 被选中但执行失败：`failed` 且 `adapter_status=LEGACY_FALLBACK_FAILED`。

legacy 成功可返回 `adapter_status=SUCCESS`，但 `compatibility.migration_status=legacy_fallback`，engine evidence 必须说明它不是 Archify evidence，且 task verification 仍为 `not_evaluated`。

## 稳定性要求

- 相同 request、backend discovery facts 与兼容矩阵必须得到相同 routing/fallback decision。
- 不能按异常消息文本、当前平台、artifact 看起来是否正常或模型偏好临时选择后端。
- 不修改 request 的 quality、visual-check、semantic-loss 或 required capabilities；legacy result
  只证明调用方显式请求的 `legacy_basic`，不得把它改名成 `standard`/`showcase` PASS。
- fallback 选择与原因必须出现在 result 和 verification evidence 中。
