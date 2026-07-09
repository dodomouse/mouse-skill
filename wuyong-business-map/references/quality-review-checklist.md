# Quality Review Checklist

- source registry 是否存在并字段完整。
- claim 是否都有 source_id。
- 公开输出是否只引用 public 可用 source。
- failed / partial source 是否被正确降级。
- code_analysis 是否只作为静态证据。
- runtime / business / hardware verified 标记是否有对应证据。
- ontology 是否覆盖现有 node.type / edge.type。
- graph 是否存在 dangling edge、unknown type、重复 node id。
- manifest 是否覆盖当前 nodes / edges / source / claim 文件。
- knowledge page 是否区分 fact、assumption、review_required、verification gap。
- 外部对象资料是否避免主观优劣判断和过期资料误用。
- raw evidence 是否留在 artifact，不进入长期正文。
- closeout 是否列出 residual risk 和下一步验证建议。
