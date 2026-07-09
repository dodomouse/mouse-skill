# Target KB Layout Contract

目标知识库不要求固定目录结构，但必须能通过配置映射到逻辑文件：

```yaml
required_logical_files:
  readme:
  source_registry:
  claim_map:
  ontology:
  graph_nodes:
  graph_edges:
  graph_manifest:
  claim_index:
  source_index:
  knowledge_index:
  changelog:
  todo_or_questions:
  conflict_log:
  verification_gap_index:
```

- 目标知识库可用 HTML、Markdown 或混合正文格式。
- skill 不假设固定目录结构。
- 目录结构由 target-kb-config.yml 或用户输入决定。
- 如果目标知识库缺少关键文件，先生成 bootstrap proposal。

路径规则：

- 配置路径应相对 `target_kb.root`，除非用户明确授权绝对路径。
- raw artifact 不应写入 narrative 正文目录。
- index 文件可以引用结构化产物，但不应复制大型 raw payload。
