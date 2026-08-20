# Legacy DiagramSpec 1.0 Compatibility

旧 `DiagramSpec 1.0` 曾同时承担 mouse-skill domain model、layout、routing、rendering 与 validation source of truth。该定位与独立 Archify Engine 重复，自本模块 0.2 起已 deprecated。

## Canonical ownership

- mouse-skill canonical domain contract：`DiagramRequest v1` / `DiagramResult v1`。
- diagram semantic/render source：Archify-owned Typed IR。
- task completion：`wuyong-verification-gate`。
- 旧 `DiagramSpec 1.0`：仅为 `source.format=legacy_diagram_spec_1_0` 的 compatibility input。

mouse-skill 不再扩展旧 spec 来追平 Archify schema，不从 Archify schema 复制字段，也不把 legacy SVG/HTML 当作新的 canonical engine output。

## 旧 envelope

旧文件通常包含：

```json
{
  "schema_version": "1.0",
  "diagram_id": "example",
  "kind": "flowchart",
  "nodes": [],
  "edges": [],
  "groups": [],
  "lanes": [],
  "panels": [],
  "footer": {}
}
```

这些字段只描述旧输入识别，不是 Archify IR contract。旧 `canvas`、`layout`、`theme`、coordinates、ports、waypoints 和 renderer hints 不得静默映射成 Archify 语义。

## Compatibility behavior

调用方必须显式设置：

```json
"source": {
  "format": "legacy_diagram_spec_1_0",
  "path": "..."
}
```

adapter 只允许三种明确结果：

- `translated`：已通过受测试、版本化且无未声明语义损失的 translator 生成新的 Archify Typed Source，并由 Archify validate；
- `legacy_fallback`：policy 允许且 legacy backend 真实支持全部要求；
- `unsupported` / `failed`：不能可靠迁移或 fallback，fail closed。

不得把旧输入当作原生 Archify IR，不得静默丢弃节点/边/branch role/layout constraints，不得仅因 legacy renderer 能生成 SVG 就声明 Archify 或 task PASS。translation warning、semantic loss、source 与产物 digest 都进入 `DiagramResult.compatibility` 和 evidence。

## 生命周期

旧 validator/renderer/patcher 只服务 compatibility tests 与 deterministic fallback。不得新增 Archify 已拥有的 layout、routing、render、viewer、visual-check 或 diagram-specific validation 功能。移除 legacy 实现前必须证明：

- 旧入口均已迁移或明确返回 migration result；
- stable-ID patch 的新路径通过 Archify validate/deliver；
- unsupported type 的 fallback/拒绝行为有测试；
- 无调用方仍把 `DiagramSpec 1.0` 或 legacy SVG 当作 canonical source。
