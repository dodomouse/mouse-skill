# DiagramSpec

`DiagramSpec` 是通用、稳定、可版本化的 JSON 格式。它是逻辑 source of truth。

顶层字段：

```json
{
  "schema_version": "1.0",
  "diagram_id": "example",
  "kind": "flowchart",
  "title": "标题",
  "subtitle": "副标题",
  "description": "图形用途",
  "canvas": {},
  "layout": {},
  "theme": {},
  "groups": [],
  "lanes": [],
  "nodes": [],
  "edges": [],
  "panels": [],
  "footer": {},
  "outputs": {}
}
```

节点字段至少支持 `id`、`type`、`text`、`description`、`x`、`y`、`rank`、`lane`、`order`、`width`、`height`、`ports`、`style`、`text_style`、`metadata`。

边字段至少支持 `id`、`source`、`target`、`source_port`、`target_port`、`routing`、`waypoints`、`direction`、`label`、`branch_role`、`style`、`metadata`。

关键规则：

- YES、NO、成功、失败、条件和状态转换标签必须属于具体 edge。
- 不得将 YES/NO 作为脱离 edge 的自由文本节点。
- renderer 必须根据 edge 的实际路径计算标签位置。
