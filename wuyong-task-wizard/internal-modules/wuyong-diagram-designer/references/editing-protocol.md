# Stable-ID Semantic Patch

stable-ID patch 保留为 mouse-skill 的语义编排能力，不成为第二套 Archify editor、validator 或 renderer。

## Canonical patch envelope

`templates/stable-id-patch.schema.json` 定义 `wuyong-stable-id-patch/v1`。每个 operation：

```json
{
  "op": "set_by_id",
  "target_id": "redis",
  "target_kind": "node",
  "match_policy": "exactly_one",
  "changes": {
    "...": "only explicitly requested public semantic fields"
  }
}
```

`changes` 对 contract 是 opaque object：mouse-skill 不复制 Archify IR schema。adapter 只能按所使用 Archify 版本的公开 Typed Source contract 应用调用方明确给出的字段；最终合法性完全由 Archify validate 决定。

## 执行不变量

1. request 必须显式引用 source 与 patch 文件；默认输出新的 patched source，禁止默认 in-place 覆盖。
2. 解析 JSON 仅为精确定位 stable ID；写出时保留 authored object key order，不做全局 key 排序、
   layout、routing 或语义 normalize。JSON whitespace 会确定性归一化为 two-space indentation，
   因此 output receipt 必须记录新 bytes/digest，不能声称 byte-preserving patch。
3. `target_kind` 与 `target_id` 必须恰好匹配一个对象；零匹配、多匹配或 relation 缺少 stable ID 均 `PATCH_FAILED`。
4. patch 不得修改 `id`，不得根据坐标、标签近似匹配或视觉位置猜语义。
5. 只改 `changes` 中明确列出的字段；其他对象和字段的 JSON 值与相对 key order 保持不变。
6. 先写调用方指定的新 source，再调用 Archify validate；delivery request 继续调用 deliver 与 required visual-check。
7. 任一 patch/validation/delivery phase 失败即 fail closed，不能用 legacy renderer 覆盖。
8. patch summary 使用独立 `wuyong-stable-id-patch-result/v1` 标识，并记录 input patch contract、
   source/patched source digest、匹配计数、变更字段和后续 Archify receipt；不得把 summary
   冒充 input patch envelope，也不得记录不必要的完整敏感内容。

## 旧 patch compatibility

旧 `DiagramSpec 1.0` 的以下操作只在 legacy compatibility 路径保留：

```text
add_node, update_node, move_node, resize_node, remove_node,
add_edge, update_edge, reroute_edge, remove_edge,
update_label, update_branch_role, update_style,
add_panel, update_panel, update_footer
```

这些操作不是新的 Archify patch contract。旧调用必须显式声明 legacy source；结果标记 compatibility migration status。不得把旧 operation 静默翻译成 `set_by_id`，除非存在覆盖该 operation/type 的受测试 translator，并显式报告 translation/loss。

## 示例目标

“把 Redis 移到 API 右侧”应被解释为：定位 `target_id=redis`，应用公开 IR 能表达的显式语义/约束字段，生成新 Typed Source，运行 Archify validate/deliver。若当前公开 IR 不提供可稳定表达该意图的字段，返回 `CAPABILITY_UNSUPPORTED` 或 `PATCH_FAILED`；不得直接修改 SVG geometry。
