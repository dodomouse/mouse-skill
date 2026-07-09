---
name: wuyong-code-map
description: 系统代码地图能力：建立跨层影响、业务行为、架构依赖、测试覆盖和运行证据链，并生成/审查静态图谱。
---

# wuyong-code-map

## 定位

`wuyong-code-map` 是通用系统代码地图能力。

它不是某个具体项目的代码地图，也不是代码评审 skill。它定义代码地图结构、节点模型、边模型、证据规则、置信度规则、扫描阶段、查询接口、业务行为映射方法、架构评审方法和代码评审集成协议。

V0.2 新增最小可执行查询内核：`scripts/code_map.py`。该内核只读取用户显式传入的代码地图 JSON 或 SQLite，不扫描真实项目，不实现语言 AST 扫描器，不自动写入真实项目 `.code-map`。

V0.4 新增项目 `.code-map` 实例协议、授权模型、只读扫描计划 CLI 和 diff-to-node 候选映射 CLI。V0.4 只输出计划和候选，不扫描 project-specific，不扫描真实业务项目，不实现 AST，不写真实 `.code-map`，候选默认都是未验证。V0.4 可基于测试文件命名和路径生成 `测试覆盖候选` 关系，但不能声明真实测试覆盖。

V0.5 新增最小静态图谱构建器：`scripts/static_graph_builder.py`。该工具只消费 V0.4 `project_scan_plan.py` 生成的 scan-plan JSON，把候选转换为最小 code-map graph JSON、JSONL 和 SQLite；不直接扫描真实项目，不实现 AST，不写真实项目 `.code-map`，所有由 scan-plan 生成的节点和边默认都是 `未验证`。V0.5 可把 `测试覆盖候选` 转为 `被测试覆盖` 候选边，仍需人工、测试结果或运行证据确认。

V0.6 新增完整代码理解底座：`project_scan_result.py` 在授权边界内生成只读扫描结果、语言 / 类别识别、fingerprint、allowed / exclude / no-touch / scope 和 JSON / Markdown 输出；`extract_structure.py` 用标准库启发式提取 Python、TS/JS、Go、Java、Rust、Shell、PowerShell、Batch、SQL、Markdown、YAML / JSON / TOML、Docker、CI、Terraform / K8s、GraphQL、Protobuf、OpenAPI 等常见结构候选；`static_graph_builder.py` 可消费 structure-result；`graph_review.py`、`code_map_freshness_gate.py`、`code_map_update.py`、`diff_overlay.py` 提供 referential / evidence / confidence / boundary / freshness / raw-evidence / review safety 检查、增量计划和候选影响 overlay。

V0.6 还新增静态探索 / 分享辅助脚本：`export_explorer_data.py`、`export_dashboard_html.py`、`guided_tour.py`、`build_share_pack.py`。这些脚本只消费显式 code-map JSON 或 explorer data，不扫描项目、不联网、不安装依赖、不启动服务、不复制外部 dashboard 实现，并保留所有置信度和证据编号。dashboard / explorer / guided tour / share pack 只能消费图谱，不能成为事实源。

V0.8 增加 V8.0 runtime foundation 集成说明：当任务需要分析多个 branch / commit / tag / PR / commit range，优先使用 `wuyong-runtime-foundation.worktree-adapter` 的 read-only worktree scan 或 lightweight git diff mode。commit / branch / ref analysis 应走 wizard 第 3 项“分析代码”，profile = `project-ref-analysis`。readonly ref analysis 可以 materialize 成 `commit_range_scan` / `branch_matrix_scan` primitives。cache key 应包含 commit_sha、work_unit_hash、prompt_template_hash 和 relevant_file_digests。默认不改代码，默认不创建 candidate patch worktree；只读 scan 可缓存结果，但最终报告的 high-risk claim 必须保留 evidence link。

## 核心目标

1. 建立源码、接口、界面控件、业务行为、数据库、外设 / 设备操作、外部系统、测试、运行证据之间的关系图。
2. 为代码评审提供可查询的事实依据。
3. 为业务行为影响分析提供界面、接口、服务、数据库 / 设备 / 外部系统的链路。
4. 为架构评审提供模块依赖、边界、循环依赖、越层访问证据。
5. 为测试建议提供受影响测试、缺失测试、推荐验证路径。
6. 为长期项目理解提供可持续更新的代码知识底座。

## 核心约束

- 默认只读。
- 不扫描真实项目，除非用户明确指定项目根目录并授权扫描。
- V0.2 不实现真实扫描器，只实现 synthetic code-map validate / export / query。
- V0.4 只生成只读扫描计划和候选索引，不实现 AST，不执行项目命令，不安装依赖。
- V0.5 输入是 scan-plan JSON，不直接读取真实项目源码。
- V0.5 可在用户显式提供的临时输出目录生成 code-map JSON / JSONL / SQLite；输出目录不能位于项目根目录内。
- V0.5 synthetic 业务行为只允许在 `synthetic-project` fixture 中生成，不能推广到真实项目。
- V0.6 `project_scan_result.py` / `extract_structure.py` 只有在授权后读取允许路径；`no_touch_paths` 命中时不得读取文件内容。
- V0.6 结构提取、diff overlay 和 graph update 只生成候选；AI-only 不能是 `已验证`。
- V0.6 stale graph 不能用于阻断级 review；只能作为 advisory 候选影响面输入。
- 静态探索 / 分享脚本只能从显式 code-map JSON 投影生成 explorer data、dashboard、guided tour 和 share pack，不能把投影结果当作新的事实源。
- 真实项目必须先提供授权文件或显式参数；没有授权时只能输出需要授权的计划。
- V0.4 diff-to-node 候选映射只能作为 changed-node 建议，不能作为事实、风险或阻断依据。
- 外部项目或上游资料只能按 no-vendor intake 吸收来源、摘要、claim map、采纳 / 拒绝结论和本地改写建议；不得复制第三方源码、全文或 skill 内容。
- Understand-Anything 只能作为 no-vendor 参考来源；不得复制其源码、插件入口、dashboard 实现、安装脚本、数据格式原文或 agent prompt。
- 测试覆盖候选边只能用于补测建议或人工确认入口，不能作为测试已覆盖、风险已消除或代码评审阻断依据。
- 不把具体项目的真实业务知识写入 aiskill。
- 具体项目画像、真实业务行为、真实代码地图应放在项目仓库或用户指定知识库。
- 不确定的判断必须标记为未验证。
- AI 推断不能单独作为已验证。
- raw evidence 不进入 Markdown context。
- raw evidence、日志、trace、截图、二进制材料只能进入 artifact root。
- Markdown context 只写 summary、manifest 和 links。
- 写入具体项目的 `.code-map` 目录前必须得到用户确认。
- 稳定结论默认生成 `knowledge-update-proposal`，不直接写长期知识库。
- V0.2 impact / behavior 只输出影响面和需要验证的事项，不输出阻断级代码评审结论。

## V0.2 CLI

优先使用：

```bash
python3 wuyong-code-map/scripts/code_map.py validate --input wuyong-code-map/selftests/合成代码地图示例.json --format json
python3 scripts/run_code_map_selftest.py
```

支持命令：

- `validate`：校验代码地图 JSON 的顶层结构、节点、边、置信度、证据编号和边端点。
- `export-jsonl`：导出 `evidence.jsonl`、`nodes.jsonl`、`edges.jsonl`。
- `build-sqlite`：生成最小 SQLite 查询库，包含 `evidence`、`nodes`、`edges` 表。
- `query-node`：按编号、名称包含、类型查询节点，并返回相关边、证据和置信度摘要。
- `impact`：按节点编号做 upstream / downstream / both 深度限制遍历，输出 JSON 或中文 Markdown 影响查询报告。
- `behavior`：按业务行为名称查询下游链路，输出 JSON 或中文 Markdown 业务行为地图。

## V0.4 项目实例协议

V0.4 定义真实项目 `.code-map` 的实例协议，但本 skill 仓库只保存通用协议和 synthetic fixture。

新增 CLI：

```bash
python3 wuyong-code-map/scripts/project_scan_plan.py --project-root wuyong-code-map/selftests/fixtures/synthetic-project --format json
python3 wuyong-code-map/scripts/diff_node_candidates.py --code-map-json wuyong-code-map/selftests/合成代码地图示例.json --changed-symbol JobExecutionService.execute --format json
python3 scripts/run_code_map_project_scan_plan_selftest.py
```

- `project_scan_plan.py`：为显式项目根目录生成只读扫描计划和浅层候选索引，受 `allowed_paths` / `exclude_paths` / `no_touch_paths` / 授权级别控制。
- `diff_node_candidates.py`：把 diff 文件、符号或接口候选映射到已有 code-map 节点或 scan-plan 候选。
- 所有候选关系默认 `未验证`，证据类型为 `source_line_candidate`。
- `测试覆盖候选` 基于命名和路径启发式生成，只说明“可能相关”，不说明测试实际覆盖该源码。
- 无匹配不能解释为无风险；命中候选也不能自动替代人工确认或当前源码证据。

## V0.5 最小静态图谱构建

V0.5 将 V0.4 scan-plan candidates 转换为最小代码地图图谱：

```bash
python3 wuyong-code-map/scripts/static_graph_builder.py --scan-plan-json <scan-plan.json> --format json
python3 scripts/run_code_map_static_graph_builder_selftest.py
```

输出顶层兼容 V0.2 查询内核：

- `说明`
- `证据`
- `节点`
- `边`

可选输出：

- `code-map.json`
- `index/files.jsonl`
- `index/api_endpoints.jsonl`
- `index/db_schema.jsonl`
- `index/tests.jsonl`
- `index/test_coverage.jsonl`
- `graph/nodes.jsonl`
- `graph/edges.jsonl`
- `graph/evidence.jsonl`
- `graph/code-map.sqlite`
- `reports/最小静态扫描报告.md`

这些输出可以被 `code_map.py validate`、`export-jsonl`、`build-sqlite`、`impact`、`behavior` 消费，也可以被 `wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/code_map_review_context.py` 作为显式 code-map JSON 消费。

## V0.6 代码理解底座

V0.6 在 V0.4 授权模型和 V0.5 图谱输出之上提供完整只读理解链路：

```bash
python3 wuyong-code-map/scripts/project_scan_result.py --project-root <project-root> --authorization <authorization.yaml> --format json
python3 wuyong-code-map/scripts/extract_structure.py --project-root <project-root> --file <relative-or-absolute-file> --format json
python3 wuyong-code-map/scripts/static_graph_builder.py --scan-plan-json <scan-plan.json> --structure-result-json <scan-result.json> --scan-result-json <scan-result.json> --format json
python3 wuyong-code-map/scripts/graph_review.py --code-map-json <code-map.json> --format json
python3 wuyong-code-map/scripts/code_map_freshness_gate.py --code-map-json <code-map.json> --scan-result-json <scan-result.json> --strict --format json
python3 wuyong-code-map/scripts/code_map_update.py --previous-code-map-json <code-map.json> --scan-result-json <scan-result.json> --plan-only --format json
python3 wuyong-code-map/scripts/diff_overlay.py --code-map-json <code-map.json> --changed-symbol <symbol> --format json
```

`code_map.py` 增加查询命令且不破坏原命令：

- `search`：按文本、类型、置信度搜索节点和边。
- `upstream`：查询上游影响候选。
- `downstream`：查询下游影响候选。
- `tests`：查询测试节点和测试覆盖候选。
- `gaps`：列出证据、置信度、边界和 review safety 缺口。

这些命令输出必须保留 `证据编号` / `evidence_id`、置信度、候选状态和安全边界。无匹配不能解释为无风险，命中候选也不能自动替代当前源码证据、测试证据或人工确认。

## 静态探索 / 分享辅助

辅助命令：

```bash
python3 wuyong-code-map/scripts/export_explorer_data.py --code-map-json <code-map.json> --format json
python3 wuyong-code-map/scripts/export_dashboard_html.py --code-map-json <code-map.json>
python3 wuyong-code-map/scripts/guided_tour.py --code-map-json <code-map.json> --format markdown
python3 wuyong-code-map/scripts/build_share_pack.py --code-map-json <code-map.json> --output-dir <share-pack> --force
```

输出：

- `explorer-data.json`：静态展示投影，包含节点、边、证据摘要、计数、过滤器和 warning。
- `dashboard.html`：单文件静态 dashboard，不加载远程资源。
- `guided-tour.md` / `guided-tour.json`：基于现有边的确定性导览。
- `share-pack/`：包含 README、manifest、explorer data、dashboard 和 guided tour 的分享包目录。

限制：

- 不读取真实项目源码。
- 不调用 LLM。
- 不复制外部 dashboard / graph explorer 实现。
- 不包含 raw evidence。
- 不包含 local scratch、intermediate 或 diff overlay。
- 不提升候选置信度。
- 不默认写项目 `.code-map`。

## 标准流程

1. 任务摄取
   确认项目根目录、允许扫描路径、排除路径、代码地图根目录、证据根目录、知识根目录、是否允许写入。

2. 项目画像
   读取或创建项目画像，描述项目类型、技术栈、核心业务域、高风险对象、架构层级、验证命令。

3. 静态扫描计划
   规划文件、符号、导入依赖、路由、接口、数据库、设备 / 外部系统、测试等扫描范围。V0.4 可以为 synthetic fixture 或已授权项目根目录生成只读扫描计划和候选索引；没有授权时只输出计划，不读取真实项目。跨 branch / commit / tag / PR / commit range 的分析优先通过 `wuyong-runtime-foundation` worktree adapter 的 read-only scan 或 lightweight git diff mode 表达。

4. 授权扫描结果和结构提取
   在授权边界内读取允许路径，生成 fingerprint、文件分类和结构候选；`no_touch_paths` 命中时不得读取内容。

5. 图谱构建计划
   定义节点、边、证据、置信度、commit 信息、更新时间的生成规则。V0.5 / V0.6 可以把 scan-plan JSON 和 structure-result JSON 转成最小静态图谱，但不会把候选升级为已验证。

6. 查询
   使用 CLI 对已有 synthetic 或显式输入代码地图执行 validate、query-node、impact、behavior、search、upstream、downstream、tests、gaps 查询。

7. 语义增强
   将代码结构映射到业务行为、界面控件、接口端点、服务方法、数据表、设备命令、外部系统调用等语义对象。前端页面、路由、组件、控件、locator、手册 / 测试用例映射和点击路径由 `wuyong-frontend-business-map` 作为 adapter 生成候选输入，再按本 skill 的节点/边、证据、置信度和图谱审查规则消费。V0.2 不自动推断真实项目语义。

8. 图谱审查和新鲜度检查
   使用 graph review / freshness gate 检查引用、证据、置信度、边界和 stale 状态；stale graph 不得用于阻断级 review。

9. 代码评审集成
   PR diff 只作为输入。V0.4 的 diff-to-node 候选映射和 V0.6 diff overlay 可作为 changed-node 建议；代码评审 skill 后续应先消费代码地图 `impact` / `behavior` / `search` 查询结果，再结合当前源码和保护机制证据输出 advisory review。

10. 证据路由
   raw evidence 进入 artifact，summary / manifest / links 进入 context。

11. 知识提案
   稳定结论默认生成 `knowledge-update-proposal`，不直接写长期知识库。

## 输出要求

所有输出必须区分事实、推断、缺口、风险和需要验证的事项。

所有节点和边必须标记置信度：

- 已验证
- 可能
- 未验证

所有重要判断必须关联 `evidence_id` 或中文 `证据编号`。没有证据编号的节点或边不能用于阻断级代码评审结论。

## 与其他 skill 的关系

- `wuyong-code-map` 替代旧的 `wuyong-source-map`。
- 原来的源码地图能力被纳入代码地图的基础静态地图能力。
- `wuyong-change-impact-reviewer` 应作为代码地图的消费方。
- `wuyong-frontend-business-map` 是本 skill 的前端适配层 / 专项 modeler，只生成页面/控件/交互、控件业务语义、测试映射和点击路径候选输入；统一图谱 schema、查询、graph review、freshness、dashboard、guided tour 和 share pack 仍由 `wuyong-code-map` 负责。
- `wuyong-evidence-guardian` 负责 raw evidence 与 Markdown summary 的边界。
- `wuyong-knowledge-router` / `wuyong-knowledge-distiller` 负责稳定结论的知识提案。

## 按需读取

- `references/代码地图总体架构.md`：需要解释代码地图分层和消费关系时读取。
- `references/图谱模型.md`：需要定义节点、边、证据、置信度字段或 V0.2 查询结果模型时读取。
- `references/扫描阶段.md`：需要规划 V0 到 V3 阶段时读取。
- `references/置信度与证据规则.md`：需要判断事实、推断和未验证项时读取。
- `references/代码评审集成.md`：需要把代码地图作为评审事实源时读取。
- `references/业务行为映射.md`：需要建立业务行为链路时读取。
- `references/架构评审规则.md`：需要做架构依赖和边界评审时读取。
- `references/项目画像.md`：需要创建或读取具体项目画像时读取。
- `references/项目代码地图实例协议.md`：需要建立真实项目 `.code-map` 实例协议、授权模型或只读扫描计划时读取。
- `references/外部图谱工具no-vendor摄取.md`：需要参考 Understand Anything 或类似外部图谱工具时读取。
- `references/静态探索导出与分享包.md`：需要导出 explorer data、dashboard、guided tour 或 share pack 时读取。
- `references/从源码地图迁移到代码地图.md`：需要解释历史迁移关系时读取。
- `templates/`：需要生成配置、项目画像、授权模板、只读扫描计划、diff 节点候选映射、图谱示例或报告骨架时读取。

## 交付与验证

最低验证：

```bash
python3 wuyong-code-map/scripts/code_map.py validate --input wuyong-code-map/selftests/合成代码地图示例.json --format json
python3 scripts/run_code_map_selftest.py
python3 scripts/run_code_map_project_scan_plan_selftest.py
python3 scripts/run_code_map_project_scan_result_selftest.py
python3 scripts/run_code_map_static_graph_builder_selftest.py
python3 scripts/run_code_map_review_update_diff_selftest.py
python3 scripts/run_code_map_full_flow_selftest.py
python3 -B wuyong-code-map/scripts/export_explorer_data.py --code-map-json wuyong-code-map/selftests/合成代码地图示例.json --format json
python3 -B wuyong-code-map/scripts/guided_tour.py --code-map-json wuyong-code-map/selftests/合成代码地图示例.json --format markdown
bash wuyong-code-map/scripts/self-test.sh
powershell -NoProfile -ExecutionPolicy Bypass -File .\wuyong-code-map\scripts\self-test.ps1
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py --schema --sync
python3 scripts/build_skill_capability_registry.py --check
```
