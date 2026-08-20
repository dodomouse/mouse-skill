# Diagram public activation

本合同只负责把公开 `$wuyong-task-wizard` 的 diagram intent 接到内部 `wuyong-diagram-designer` facade；它不拥有 Archify IR、renderer、task truth 或安装行为。

## Trigger 与零成本负路径

仅当 Instruction Analysis 发现绘图、diagram delivery/validation/compare、visual-check 或 stable-ID edit 候选意图时，调用安装内的 `scripts/diagram_activation_bridge.py`。Bridge 使用同安装目录的 deterministic route engine；route 的 `optional_modules` 是唯一 module handoff。`secondary_route_id=<primary>.diagram` 只是诊断字段，不得直接交给 exact-route loader。

当 `wuyong-diagram-designer` 不在 `optional_modules` 时，结果必须是 `NOT_ACTIVATED`，且不得加载 `MODULE.md`、调用 facade、探测 Archify、创建 temp/output 或触发 legacy fallback。显式 `text only`、`do not draw`、`不要画图` 等 negative intent 优先。

## 正向输入与调用

正向路径先由 loader 校验 Registry/capability alignment、解析 `wuyong-diagram-designer` 并读取其 `MODULE.md`，随后才读取调用方依据 task context 准备的 canonical `DiagramRequest v1` 文件；Bridge 不从自然语言伪造 Archify Typed Source。缺少、不可读或版本错误的 request 必须在 facade/Archify invocation 前返回 `INVALID_REQUEST`，已解析的 module evidence 保留在结果中。

```powershell
py -3 wuyong-task-wizard/scripts/diagram_activation_bridge.py `
  --user-text "Create a workflow diagram." `
  --diagram-request D:\authorized\inputs\diagram-request.json `
  --diagram-result D:\authorized\results\diagram-result.json `
  --temp-root D:\authorized\temp `
  --cwd D:\authorized\repo
```

可选 `--task-intent`、`--archify-bin`、`--archify-root`、`--archify-version`、`--node-executable` 和正数 `--timeout-seconds` 原样进入稳定 facade contract。路径授权仍由 Wizard/Scope 决定；Bridge 不创建授权。

## Registry 与结果

Bridge 调用 loader `resolve wuyong-diagram-designer`，并严格读取 Registry record：

```json
{
  "activation": {
    "kind": "python-cli",
    "entrypoint": "<repository-relative .py>",
    "input_schema": "<repository-relative .json>",
    "output_schema": "<repository-relative .json>"
  }
}
```

三个路径必须存在、留在 module root、登记在对应 scripts/templates inventory，并与 `module.capability.json` 的顶层 `facade` 三路径一致；`invocation` 仍只承载 INTERNAL_ONLY 三个布尔分类字段。未知 kind、额外/缺失字段、路径逃逸、loader/facade exception、非 JSON stdout、schema/request-id mismatch 或非零退出均 fail closed。

Bridge stdout 是 `wuyong-diagram-activation/v1` envelope：`route`、精简 `module`、`facade`、`diagram_result` 与 `errors`。正向只有 facade exit `0` 且 `DiagramResult.adapter_status=SUCCESS` 才是 `SUCCESS`；negative `NOT_ACTIVATED` 也是正常零副作用退出。`diagram_result.engine_evidence` 与 `task_verification` 必须保持分层，Bridge 不修改或提升 task verification。

## 安装边界

Bridge、packaged route engine、loader、Registry 和 diagram module 都必须位于 `wuyong-task-wizard/` 安装树中；运行不得依赖仓库根 `scripts/`。Packaged route engine 是根 canonical route source 的 byte-identical projection，由 routing consistency test 防漂移。
