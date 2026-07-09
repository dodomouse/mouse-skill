# Editing Protocol

修改已有图时：

1. 先读取 `DiagramSpec`。
2. 根据 node/edge/panel/footer ID 定位。
3. 仅修改目标对象。
4. 重新验证。
5. 重新渲染。
6. 输出 patch summary。
7. 不无故改变其他节点位置。
8. 不重新生成整张图的文字内容。

支持操作：

- `add_node`
- `update_node`
- `move_node`
- `resize_node`
- `remove_node`
- `add_edge`
- `update_edge`
- `reroute_edge`
- `remove_edge`
- `update_label`
- `update_branch_role`
- `update_style`
- `add_panel`
- `update_panel`
- `update_footer`

示例：

```json
{
  "operations": [
    {
      "op": "update_edge",
      "id": "edge-decision-no",
      "source_port": "right",
      "target": "network-diagnosis",
      "target_port": "left",
      "branch_role": "no",
      "label": "NO"
    }
  ]
}
```
