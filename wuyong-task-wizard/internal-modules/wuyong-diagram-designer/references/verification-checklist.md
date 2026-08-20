# Diagram Verification Checklist

Diagram verification 分为互不替代的两层。

## 1. Archify engine evidence

对 `deliver` 请求至少验证：

- request contract、type mapping、version/capability evidence 已通过；
- `validate <type> <source> --json` return code 为 0，receipt 可解析且 `ok=true`；
- `deliver <type> <source> <output.html> --json` return code 为 0，receipt 可解析且 `ok=true`；与 HTML 同 stem 的精确 receipt sidecar 必须存在，其 raw bytes 与 stdout 完全一致，并绑定原 source 与最终 output identity；
- request 要求独立产物时，`export <output.html> --svg <output.svg> --png <output.png> --json` return code 为 0，receipt 绑定原 HTML 与两个输出，且 SVG/PNG 签名、bytes/SHA-256 重算一致；
- artifact 存在，bytes/SHA-256 与 receipt 匹配；
- `visual_check=required` 时实际运行 `visual-check <output.html> --json`，exit 0 且 containment、capture 与十项 objective receipt 成功；exit 2/skipped/unavailable 不能算 PASS；
- diagnostics、argv、return code、stdout digest、stderr summary、receipt raw object 与 artifact provenance 被记录；
- stdout/stderr 的 observed bytes、SHA、独立 truncation flags 与 `termination_reason` 被记录；limit/timeout/非 completed boundary 均 fail closed 并清理进程树；
- automated visual-check 通过后，人工 `visual_review_status` 仍为 `pending`，除非有独立人工证据。

对 `validate`、`compare`、`patch` 只运行其 contract 所需 phase，但不得省略相应 receipt 与 digest 验证。

以下状态必须 fail closed：

```text
UNAVAILABLE
VERSION_UNSUPPORTED
CAPABILITY_UNSUPPORTED
INVOCATION_FAILED
VALIDATION_FAILED
DELIVERY_FAILED
EXPORT_FAILED
VISUAL_CHECK_FAILED
COMPARISON_FAILED
PATCH_FAILED
LEGACY_FALLBACK_FAILED
```

legacy fallback 成功只能证明 legacy path 按其有限 contract 运行；不得标记为 Archify PASS，也不得声称具备其没有的 visual-check/compare/export evidence。

## 2. mouse-skill task verification

Verification Gate 独立检查：

- diagram 是否属于 task scope，required artifact 是否存在；
- source 中的业务/代码/架构事实是否由仓库、用户输入或可追溯 source 支持；
- acceptance criteria、required commands、artifact provenance 与 scope audit 是否满足；
- diagram diagnostics/known limitations 是否影响任务完成；
- task 状态只能由 Gate 输出 `pass|partial|blocked|unverified|waived_by_user`。

adapter 不拥有这些判断。其 `DiagramResult.task_verification` 必须是：

```json
{
  "authority": "wuyong-verification-gate",
  "status": "not_evaluated",
  "acceptance_ids": [],
  "evidence_ids": [],
  "reason": "diagram engine evidence does not establish task truth"
}
```

即使 `engine_evidence.status=pass`，也不得自动改为 task PASS。

## Direct / Managed 记录

- Direct Execution：在当前 Verification Gate 记录真实命令、exit code、receipt/artifact digest 与风险映射；不创建 runtime ledger 或持久化 context/artifact 根。
- Managed Workflow：由 Workflow Runtime 保存 result/receipt/artifact 的链接、provenance 和 reconciliation；本模块不直接修改 workflow 状态。

## Boundary checks

- mouse-skill 无 Archify internal import、vendor、schema/renderer/layout/viewer copy。
- 正式代码无开发机 Archify 绝对路径。
- 非 diagram route 不读取 integration references、不执行 discovery/doctor。
- unsupported type 与 fallback decision 对相同输入确定一致。
- legacy DiagramSpec/patch migration 显式且有 compatibility tests。
- hermetic/fake CLI tests 只证明 mouse-skill route、facade、failure classification 与 evidence normalization，不能替代真实 Archify E2E。
- 真实验收矩阵必须覆盖 architecture、workflow、sequence、dataflow、lifecycle 五类 deliver + export + visual-check、architecture compare，以及 stable-ID patch 后的 validate/deliver/export/visual-check；compare 本身以 base/head、完整性、receipt sidecar 与 delta 输出摘要为 oracle，不伪造未请求的 visual-check。所有 source、receipt、HTML、SVG、PNG、截图和 contact sheet 都要复算 bytes/SHA-256。
- 自动 containment/capture PASS 只产生 engine evidence；没有独立人工权威时 `visual_review_status` 必须保持 `pending`。
- Wave D3 的 5/5 deliver+export+visual-check、1/1 compare、1/1 patch 真实 run 只证明上述矩阵；其他 mouse diagram kinds 与人工视觉质量仍不得写成已验证。仓库内五类 SVG/PNG review bundle 是可复核投影，不把 automated objective PASS 提升为人工或任务 PASS。
