# Verification Checklist

验证至少覆盖：

- JSON 可解析，`schema_version` 支持，`kind` 合法，必填字段存在。
- node ID 唯一，节点类型合法，节点位于 canvas 内，width/height 为正数，port 名称唯一且位于节点边界。
- edge ID 唯一，source/target 存在，source_port/target_port 合法，无 dangling edge，无零长度 edge，无完全重复 edge。
- waypoints 位于 canvas 内，branch_role 与 label 一致，标签绑定 edge，箭头方向合法。
- binary decision 有且仅有一个 yes/true 分支和一个 no/false 分支。
- YES/NO 不能是自由文本节点，不能重复、缺失、共享 edge ID 或指向同一 edge。
- 检测节点重叠、edge 穿过无关节点、明显交叉、标签与节点重叠、文字溢出、画布越界、panel/footer 冲突。
- SVG 是合法 XML，包含 title 和 desc，所有 node/edge DOM ID 存在，需要箭头的边具有 marker，viewBox 合法，无外部网络资源、嵌入字体二进制、脚本注入和随机不可复现 ID。

只有 `errors` 为空时，`final_decision` 才能为 `pass`。
