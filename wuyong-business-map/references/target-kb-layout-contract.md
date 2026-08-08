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
- 目录结构由 `kb-config.yml`、用户给出的路径、唯一现有 manifest/config 或项目默认 `.business-map` 决定。
- 明确初始化/维护任务缺少关键文件时，运行 `scripts/business_kb_bootstrap.py` 创建最小兼容结构；这不需要单独写入确认，也不得虚构业务事实。
- bootstrap 必须解析真实 repository root、拒绝 symlink/reparse 逃逸，并在任何写入前检查所有
  `--no-touch-path`；仓库外 root 只有当前用户请求已经给出该路径时才允许。
- bootstrap 的 14 个 canonical 文件使用 exclusive create；进程内失败回滚本次创建，Task Init 负责项目级 transaction。进程崩溃残留按幂等补齐处理，不宣称跨进程原子性。

路径规则：

- 配置路径应相对 `target_kb.root`；仓库外绝对 root 必须来自当前用户请求。
- raw artifact 不应写入 narrative 正文目录。
- index 文件可以引用结构化产物，但不应复制大型 raw payload。
