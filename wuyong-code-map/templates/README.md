# templates 目录

本目录保存 `wuyong-code-map` 的通用输出模板。

模板用于创建代码地图配置、项目画像、节点和边示例、影响查询报告、业务行为地图、架构评审和代码评审地图查询材料。

V0.2 新增最小查询内核后，以下模板是 CLI 输出的 Markdown 对齐目标：

- `影响查询报告模板.md`
- `业务行为地图模板.md`
- `代码评审地图查询模板.md`

V0.2 CLI 支持：

- `validate`
- `export-jsonl`
- `build-sqlite`
- `query-node`
- `impact`
- `behavior`

V0.4 新增项目实例协议相关模板：

- `项目代码地图授权模板.yaml`
- `只读扫描计划模板.md`
- `diff节点候选映射模板.md`
- `.code-mapignore模板`

V0.4 CLI 支持：

- `project_scan_plan.py`：生成只读扫描计划和浅层候选索引。
- `diff_node_candidates.py`：把 diff 文件、符号或接口映射成 code-map 节点候选。

V0.5 CLI 支持：

- `static_graph_builder.py`：把 scan-plan JSON 转换为最小 code-map graph JSON、JSONL、SQLite 和最小静态扫描报告。

V0.5 输出对齐：

- `code-map.json`
- `graph/evidence.jsonl`
- `graph/nodes.jsonl`
- `graph/edges.jsonl`
- `graph/code-map.sqlite`
- `reports/最小静态扫描报告.md`

V0.6 CLI 支持：

- `project_scan_result.py`：当前任务扫描结果、语言 / 类别识别、fingerprint、scope 和 JSON / Markdown 输出。
- `extract_structure.py`：标准库启发式结构候选提取。
- `graph_review.py`：referential / evidence / confidence / boundary / freshness / raw-evidence / review safety 检查。
- `code_map_freshness_gate.py`：fingerprint / commit 新鲜度 gate。
- `code_map_update.py`：增量更新计划和受控图谱合并。
- `diff_overlay.py`：candidate-only diff 影响候选。

静态探索 / 分享辅助模板：

- `no-vendor摄取模板.md`
- `explorer数据导出模板.json`
- `dashboard静态导出模板.md`
- `guided-tour模板.md`
- `share-pack清单模板.md`
- `share-pack.gitignore模板`

对应脚本：

- `export_explorer_data.py`：从 code-map JSON 生成 explorer data。
- `export_dashboard_html.py`：从 code-map JSON 或 explorer data 生成单文件静态 dashboard。
- `guided_tour.py`：基于现有边生成确定性导览。
- `build_share_pack.py`：组装不含 raw evidence 的分享包。

注意：

- 模板只提供通用结构和 synthetic 示例。
- synthetic 示例不代表真实项目事实。
- 当前代码地图任务默认可以扫描当前项目；可选边界配置只提供 filters、exclude、`no_touch` 和仓库外目标。
- 只读扫描计划和 diff 节点映射中的候选默认都是 `未验证`。
- V0.5 从 scan-plan 生成的节点和边默认都是 `未验证`。
- V0.6 从 scan-result、structure-result、diff overlay 或 graph update 生成的节点、边和 finding 默认都是候选；AI-only 不能是 `已验证`。
- stale graph 不能用于阻断级 review。
- 测试覆盖候选边默认 `未验证`，只用于补测建议或人工确认，不能声明真实测试覆盖。
- 外部项目资料吸收遵循 no-vendor，只保留来源、摘要、claim map、采纳 / 拒绝结论和本地改写建议。
- 静态 dashboard、guided tour 和 share pack 只能消费显式 code-map JSON 或 explorer data，不能复制外部项目实现。
- share pack 不包含 raw evidence、local scratch、intermediate 或 diff overlay。
- `.code-mapignore` 和 share-pack `.gitignore` 模板默认排除 secrets、raw evidence、scratch、intermediate 和 diff overlay。
- synthetic 业务行为只适用于 synthetic fixture。
- 候选只能用于 changed-node 建议，不能作为已验证事实。
- 当前生成或更新任务可以直接写具体项目 `.code-map`；仓库外用户指定知识库仍受目标边界约束。
- raw evidence 不进入 Markdown context，Markdown 只写 summary、manifest 和 links。
