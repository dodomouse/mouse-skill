# wuyong-code-map

## 定位

`wuyong-code-map` 是通用内部 support skill，用于定义系统代码地图的方法、schema、模板、证据规则、查询内核和集成协议。

它替代旧的 `wuyong-source-map`。旧的源码地图能力被纳入代码地图的基础静态地图能力。

## Unified Graph IR 1.x

当前集群共享的机器图合同是内部 `wuyong-graph-ir/v1`，canonical 实现与 schema 位于
`wuyong-task-wizard/internal-runtime/graph-ir/`。它与下文 Code Map 历史能力版本
V0.2 / V0.4 / V0.5 / V0.6 是不同维度：前者是 Code Map 与 Business Map 共用的 IR component
version，后者是 Code Map legacy format、扫描器和 builder 的演进版本。

`scripts/unified_graph_adapter.py` 提供 legacy Code Map JSON 的双向语义投影和确定性查询；
`scripts/python_ast_graph_extractor.py` 对显式 Python 文件使用标准库 AST，语法错误时降级为
candidate-only regex fallback。stable entity ID 不包含行号或 commit；行号只进入 locator，commit
只进入 evidence。Graph JSON / JSONL / SQLite index、changeset、temporal query、community summary
与 context bundle 均由共享 core 提供；SQLite 与 projection 可重建且不是事实源。

Graph IR 查询支持 node / edge / evidence / estimated-token 四类预算，并返回 `shown`、`total`、
`budget`、`truncated`、稳定截断原因和 `complete|truncated|not_indexed|stale|blind_spot|confirmed_absence`
状态。context bundle 严格按结果 ID 切片，不回填已选节点之间的其他边。详见
`references/有界查询与上下文切片.md`。

## V0.2 能力

V0.2 增加 deterministic synthetic 最小可执行查询内核：

```bash
python3 wuyong-code-map/scripts/code_map.py validate --input wuyong-code-map/selftests/合成代码地图示例.json --format json
python3 scripts/run_code_map_selftest.py
```

支持命令：

- `validate`
- `export-jsonl`
- `build-sqlite`
- `query-node`
- `impact`
- `behavior`

V0.2 发布时的 JSON / SQLite 只是后续真实扫描器和 code review integration 的基础；这段是版本能力说明，不代表当前生成路径。当前实现仍不提供完整语言 AST，但已能从真实仓库静态扫描结果生成项目内 canonical `.code-map` artifact。

## V0.4 能力

V0.4 建立真实项目 `.code-map` 实例协议和只读扫描计划协议：

```bash
python3 wuyong-code-map/scripts/project_scan_plan.py --project-root wuyong-code-map/selftests/fixtures/synthetic-project --format json
python3 wuyong-code-map/scripts/diff_node_candidates.py --code-map-json wuyong-code-map/selftests/合成代码地图示例.json --changed-symbol JobExecutionService.execute --format json
python3 scripts/run_code_map_project_scan_plan_selftest.py
```

V0.4 发布时只提供 deterministic synthetic selftest、边界模型、浅层候选识别和 diff-to-node 候选映射。当前 generate/update 路径已在同一 repository/no-touch 边界内组合这些候选和 V0.5 builder，持久化真实项目 artifact；候选仍是 `未验证`，不执行项目命令。

当前任务明确要求生成、更新或分析代码地图时可以直接扫描当前仓库；边界配置只负责 exclude、`no_touch` 和仓库外显式目标。候选索引、测试覆盖候选和 diff 节点候选映射默认都是 `未验证`，只能作为 changed-node 建议与补测建议，不能作为已验证事实或阻断级评审依据。

## V0.5 能力

V0.5 增加最小静态图谱构建器：

```bash
python3 wuyong-code-map/scripts/static_graph_builder.py --scan-plan-json <scan-plan.json> --format json
python3 scripts/run_code_map_static_graph_builder_selftest.py
```

V0.5 的输入是 V0.4 `project_scan_plan.py` 生成的 scan-plan JSON，不直接扫描真实项目。它把 scan-plan candidates 转换为可被 V0.2 查询内核消费的最小 code-map graph：

- `code-map.json`
- `graph/evidence.jsonl`
- `graph/nodes.jsonl`
- `graph/edges.jsonl`
- `graph/code-map.sqlite`
- `index/files.jsonl`
- `index/api_endpoints.jsonl`
- `index/db_schema.jsonl`
- `index/tests.jsonl`
- `index/test_coverage.jsonl`

生成的 code-map JSON 可以继续用于 `validate`、`export-jsonl`、`build-sqlite`、`impact`、`behavior`，也可以作为 Verification Gate 的 Code Map Review Context 显式输入。所有由 scan-plan 生成的节点和边默认都是 `未验证`，测试覆盖边也只是候选关系，不能解释为测试已覆盖。synthetic 业务行为只适用于 `synthetic-project` fixture，不能推广为真实项目知识。

## V0.6 完整代码理解底座

V0.6 增加当前任务内的扫描结果、标准库启发式结构提取、结构结果图谱构建、图谱审查、新鲜度 / 增量 / diff overlay、查询增强、静态探索导出、导览和分享包：

```bash
python3 wuyong-code-map/scripts/project_scan_result.py --project-root <project-root> --format json
python3 wuyong-code-map/scripts/extract_structure.py --project-root <project-root> --file <relative-or-absolute-file> --format json
python3 wuyong-code-map/scripts/static_graph_builder.py --scan-plan-json <scan-plan.json> --structure-result-json <scan-result.json> --scan-result-json <scan-result.json> --format json
python3 wuyong-code-map/scripts/graph_review.py --code-map-json <code-map.json> --format json
python3 wuyong-code-map/scripts/code_map_freshness_gate.py --code-map-json <code-map.json> --scan-result-json <scan-result.json> --strict --format json
python3 wuyong-code-map/scripts/code_map_update.py --previous-code-map-json <code-map.json> --scan-result-json <scan-result.json> --plan-only --format json
python3 wuyong-code-map/scripts/diff_overlay.py --code-map-json <code-map.json> --changed-symbol <symbol> --format json
python3 wuyong-code-map/scripts/code_map.py search --input <code-map.json> --query <text> --format json
python3 wuyong-code-map/scripts/code_map.py upstream --input <code-map.json> --node-id <node-id> --format json
python3 wuyong-code-map/scripts/code_map.py downstream --input <code-map.json> --node-id <node-id> --format json
python3 wuyong-code-map/scripts/code_map.py tests --input <code-map.json> --node-id <node-id> --format json
python3 wuyong-code-map/scripts/code_map.py gaps --input <code-map.json> --format json
python3 wuyong-code-map/scripts/export_explorer_data.py --code-map-json wuyong-code-map/selftests/合成代码地图示例.json --format json
python3 wuyong-code-map/scripts/export_dashboard_html.py --code-map-json wuyong-code-map/selftests/合成代码地图示例.json
python3 wuyong-code-map/scripts/guided_tour.py --code-map-json wuyong-code-map/selftests/合成代码地图示例.json --format markdown
python3 wuyong-code-map/scripts/build_share_pack.py --code-map-json wuyong-code-map/selftests/合成代码地图示例.json --output-dir <share-pack> --force
```

用户明确要求生成、更新或分析当前项目代码地图时，该任务直接授权读取当前仓库并写入项目内 `.code-map`；`project_scan_result.py` 和 `extract_structure.py` 仍严格跳过 `no_touch_paths` 和仓库外路径。`--authorization` 只保留为兼容边界配置，`--write-authorized` 是无交互的 deprecated no-op。结构提取是标准库启发式候选，覆盖 Python、TS/JS、Go、Java、Rust、Shell、PowerShell、Batch、SQL、Markdown、YAML / JSON / TOML、Docker、CI、Terraform / K8s、GraphQL、Protobuf 和 OpenAPI 等常见文件类型，输出默认都是 `未验证`。

`project_scan_plan.py --out-dir .code-map` 会在受检的 repository/no-touch 边界内原子物化 `扫描计划.json`、`code-map.json`、`graph/nodes.jsonl`、`graph/edges.jsonl`、`graph/evidence.jsonl`、查询索引以及 `index/manifest.json`。Manifest 保存每个 artifact 的 SHA-256 和字节数；图谱只记录扫描器实际观察到的仓库、文件和静态候选，不制造业务事实。现有 symlink、reparse point 或 junction 输出根/父路径会被拒绝。

已拥有项目级原子 transaction 的内部调用方可导入 `project_scan_plan.py` 的 `build_canonical_artifact_bundle(scan_plan)`。它返回从 `.code-map/` 起算的 POSIX 相对路径到 bytes 的映射，不写目标仓库；Task Init 应把该映射直接并入自己的 candidate-writes，不建立第二套写入授权或生命周期。

`graph_review.py` 只检查 referential / evidence / confidence / boundary / freshness / raw-evidence / code-review-safety 约束。`diff_overlay.py` 只输出影响候选，不能说明无风险。stale graph 不能用于阻断级 review。dashboard、explorer data、guided tour 和 share pack 都只是图谱投影，不能成为事实源。

这些脚本不安装依赖、不联网、不启动服务、不复制 Understand-Anything 源码。它们只从已有 code-map JSON 或当前任务扫描结果生成候选图谱、`explorer-data.json`、单文件 `dashboard.html`、确定性 `guided-tour.md` 和 share pack manifest，并保留所有置信度和证据编号。

## 边界

- 不绑定 project-specific 或任何具体项目。
- 只有当前任务要求生成、更新或分析代码地图时扫描真实项目。
- 不直接把 V0.5 scan-plan 或 V0.6 structure-result 图谱构建当成真实项目扫描。
- 不把具体项目业务知识写入 aiskill。
- 不把 synthetic 示例推广成真实项目事实。
- 不把候选映射当成真实项目事实。
- 不读取 `no_touch_paths` 命中的文件内容。
- 不把 AI 推断当事实；AI-only 不能是 `已验证`。
- stale graph 不能用于阻断级 review。
- dashboard / explorer / guided tour / share pack 不能成为事实源。
- 不 vendor Understand-Anything 或其他外部项目源码；上游项目研究只保留来源、claim/adoption，用户显式提供且通过 revision/digest/manifest 校验的 artifact 只转换为 candidate-only Graph IR。
- 不把外部交互 dashboard、guided tour、share graph 设计复制为源码；本地只做 no-vendor 的静态投影和模板。
- 不把测试覆盖候选边当成真实测试覆盖、风险已消除或评审阻断依据。
- 当前任务要求生成或更新代码地图时直接写项目内 `.code-map`；仓库外写入仍要求用户指定目标。
- 真实项目地图应保存在具体项目的 `.code-map` 或用户指定知识库。
- aiskill 只保存通用方法、schema、模板、证据规则、查询内核和集成协议。

## 主要内容

- `scripts/code_map.py`：V0.2 synthetic code-map validate / export / SQLite / query / impact / behavior CLI。
- `scripts/project_scan_plan.py`：V0.4 项目只读扫描计划和候选索引 CLI。
- `scripts/project_scan_result.py`：V0.6 当前任务授权的扫描结果、语言 / 类别识别、fingerprint、exclude / no-touch / scope、JSON / Markdown 输出 CLI。
- `scripts/extract_structure.py`：V0.6 标准库启发式结构提取 CLI。
- `scripts/diff_node_candidates.py`：V0.4 diff-to-node 候选映射 CLI。
- `scripts/static_graph_builder.py`：V0.5 scan-plan 和 V0.6 structure-result 到最小 code-map graph / JSONL / SQLite 的构建 CLI。
- `scripts/graph_review.py`：V0.6 图谱引用、证据、置信度、边界、新鲜度和 review safety 检查 CLI。
- `scripts/code_map_update.py`：fingerprint no-op、受控合并和 depth-1 反向依赖闭包；只有
  `full_build_completed=true` 且 `coverage_status=full` 才可把空闭包报为 complete，否则输出
  `partial` 与 `dependency_edge_coverage_partial`。
- `scripts/code_map_freshness_gate.py`：V0.6 图谱 fingerprint / commit 新鲜度 gate。
- `scripts/diff_overlay.py`：V0.6 candidate-only diff 影响候选 overlay。
- `scripts/export_explorer_data.py`：从显式 code-map JSON 导出静态 explorer data。
- `scripts/export_dashboard_html.py`：从 code-map JSON 或 explorer data 生成单文件静态 dashboard。
- `scripts/guided_tour.py`：基于现有图谱边生成确定性 guided tour。
- `scripts/build_share_pack.py`：组装不含 raw evidence 的分享包目录。
- `scripts/unified_graph_adapter.py`：Code Map legacy JSON 与 `wuyong-graph-ir/v1` 双向 adapter、deterministic query。
- `scripts/external_graph_provider_intake.py`：固定 revision/artifact 与候选摘要的 provider-neutral 摄取；
  非零 revision 必须提供精确 `--base-graph`，生成可应用的 candidate-only add/update/remove delta。
- `scripts/python_ast_graph_extractor.py`：Python AST Graph IR extractor 与 candidate-only regex fallback。
- `scripts/unified_graph_selftest.py`：Graph IR schema、changeset、query、projection、legacy adapter 和 extractor targeted contract。
- `references/`：代码地图总体架构、图谱模型、扫描阶段、证据规则、评审集成、业务行为映射、架构评审规则、项目画像规范、项目代码地图实例协议和历史迁移说明。
- `references/外部图谱工具no-vendor摄取.md`：Understand Anything no-vendor intake 和本地采纳决策。
- `references/有界查询与上下文切片.md`：共享 Graph IR 有界查询、Honest Zero 与精确 Agent context bundle 合同。
- `references/外部图谱Provider候选摄取.md`：外部图谱 artifact 的不执行、不安装、低置信度候选摄取合同。
- `references/静态探索导出与分享包.md`：explorer data、dashboard、guided tour 和 share pack 输出协议。
- `templates/`：代码地图配置、项目画像、兼容边界配置、扫描计划、diff 节点候选映射、节点和边示例、影响查询报告、业务行为地图、架构评审、代码评审查询、no-vendor intake、dashboard、guided tour 和 share pack 模板。
- `selftests/合成代码地图示例.json`：不包含真实项目业务知识的 synthetic 示例。
- `selftests/fixtures/synthetic-project/`：V0.4 synthetic 项目 fixture，用于验证只读扫描计划协议。
- `scripts/self-test.sh` / `scripts/self-test.ps1`：结构、迁移、V0.2 查询内核、V0.4 只读扫描计划、V0.5 最小静态图谱构建和 V0.6 full-flow 自检。

## 验证

```bash
python3 wuyong-code-map/scripts/code_map.py validate --input wuyong-code-map/selftests/合成代码地图示例.json --format json
python3 scripts/run_code_map_selftest.py
python3 scripts/run_code_map_project_scan_plan_selftest.py
python3 scripts/run_code_map_project_scan_result_selftest.py
python3 scripts/run_code_map_static_graph_builder_selftest.py
python3 scripts/run_code_map_review_update_diff_selftest.py
python3 scripts/run_code_map_full_flow_selftest.py
python3 wuyong-code-map/scripts/unified_graph_selftest.py
bash wuyong-code-map/scripts/self-test.sh
python3 -B wuyong-code-map/scripts/export_explorer_data.py --code-map-json wuyong-code-map/selftests/合成代码地图示例.json --format json
python3 -B wuyong-code-map/scripts/guided_tour.py --code-map-json wuyong-code-map/selftests/合成代码地图示例.json --format markdown
```

PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\wuyong-code-map\scripts\self-test.ps1
```
