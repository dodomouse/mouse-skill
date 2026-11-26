---
name: wuyong-code-map
description: 确定性代码地图：建立跨层影响、业务行为、架构依赖、测试覆盖候选与可追溯运行结果，并审查静态图谱。
---

# wuyong-code-map

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
```

## 定位

`wuyong-code-map` 是通用领域能力，不绑定具体项目，也不接管 workflow、任务 lifecycle、代码评审或 Verification Gate。它提供 code-map schema、边界受控扫描、静态图谱构建、deterministic impact query、证据与置信度治理。

跨 Code Map / Business Map 的当前机器合同是内部 component `wuyong-graph-ir/v1`，由
`../wuyong-task-wizard/internal-runtime/graph-ir/` 单点实现。它不改变 legacy Code Map
V0.2 / V0.4 / V0.5 / V0.6 的格式版本含义。Code Map 通过
`scripts/unified_graph_adapter.py` 双向适配，不能复制共享 validator 或把 projection 当事实源。
Graph IR 将稳定 source identity 与具体 Evidence Observation 分离；增量 ChangeSet 可在同一
revision 显式加入 immutable evidence 及引用它的 node/edge。删除 node 时 incident edge 必须由
ChangeSet 明确删除，不能隐式级联修改未声明图状态。

Graph IR 查询按 node/edge/evidence/token 设界并报告 shown/total、截断与 Honest Zero；未知或
stale 起点不静默，bundle 不回填结果外事实。细节按需读 `references/有界查询与上下文切片.md`。

Code Map 有两个入口：用户显式 BUILD/UPDATE/QUERY（完整 BUILD 保留），或 Wizard development write task
在 code freeze 后按 final actual diff 做 touched-scope incremental sync。复用现有 plan/update/overlay/candidate
脚本；缺图只建 `coverage_mode: incremental`、`coverage_status: partial`、`full_build_completed: false` seed，
不自动全仓 BUILD。用户明确生成/更新/分析时已授权项目内 `.code-map` 写入；no_touch、readonly、freeze 和仓库边界仍硬约束。

## 核心对象与可信度

图谱至少区分：

- nodes：file、symbol、module、route、API、UI control、service、database、device、external system、test、business behavior；
- edges：imports、calls、routes-to、reads/writes、triggers、covers-candidate、upstream/downstream、behavior-chain；
- evidence：`evidence_id`、source path、commit/ref、capture method、artifact link、freshness；
- claims：事实、推断、缺口、风险与待验证事项。

所有重要节点、边和结论都必须有 evidence provenance 与置信度：`已验证|可能|未验证`。AI 推断、文件名启发式、测试覆盖候选、diff overlay 与静态结构候选不得单独升级为“已验证”。没有 evidence_id 的对象不得支持阻断级结论。

raw evidence、日志、trace、截图与二进制只进 ARTIFACT_ROOT；Markdown context 只保存 summary、manifest 与 links。

## 任务授权与边界

- 生成、更新或分析当前项目代码地图时直接扫描当前项目；不产生第二次 scan/write confirmation。
- `no_touch_paths` 命中时不得读取文件内容。
- 项目内 `.code-map`、project profile 和图谱由当前任务直接持久化；仓库外写入必须有用户指定目标。
- 跨 branch/commit/tag/PR/range 只做 readonly scan 或 lightweight diff；需要隔离时由 `wuyong-task-wizard/internal-runtime/foundation` 中受准入条件约束的 worktree adapter 提供，不能恢复调度器。
- dashboard、explorer、guided tour 与 share pack 是图谱投影，不是事实源。
- stale graph 只能 advisory；先通过 freshness gate 才可参与高风险 review。
- 外部项目研究仅留来源/claim/adoption；显式且通过 revision/digest 校验的 artifact 只转 candidate-only Graph IR，绝不安装、执行或复制 provider。

## 确定性能力

主要脚本职责：

- `code_map.py`：validate、export-jsonl、build-sqlite、query-node、impact、behavior；
- `project_scan_plan.py`：根据仓库边界、exclude 与 `no_touch` 生成 scan plan，并物化 `code-map.json`、graph JSONL、query indexes 与带 hash 的 `index/manifest.json`；当前生成/更新代码地图任务已授权当前仓库读取与项目内 `.code-map` 写入；
- 内部原子 transaction 通过 `build_canonical_artifact_bundle(scan_plan)` 获取相对 `.code-map/` 的 bytes 映射；该接口本身不写目标仓库。
- `project_scan_result.py`：在同一任务边界内生成 fingerprint、语言/类别与文件 manifest；不要求第二次 scan/write confirmation；
- `extract_structure.py`：标准库启发式提取常见语言与配置结构候选；
- `frontend_source_map_validate.py`：校验 route、page、component、dependency、control 与 test candidate 的前端源码拓扑；
- `static_graph_builder.py`：把 scan/structure result 转为 JSON、JSONL、SQLite 候选图；
- `graph_review.py`、`code_map_freshness_gate.py`：检查引用、证据、置信度、边界与新鲜度；
- `code_map_update.py`、`diff_overlay.py`：生成增量更新计划与 changed-node 候选；
- `export_explorer_data.py`、`guided_tour.py`、`build_share_pack.py`：从显式图谱生成只读投影。
- `unified_graph_adapter.py`、`python_ast_graph_extractor.py`：消费 `wuyong-graph-ir/v1`，提供 legacy 双向映射、确定性 query 与 Python AST / regex candidate extractor。

`impact` / `behavior` 必须是 deterministic impact query：输入固定图谱与参数时，节点遍历、深度、方向、evidence links 与 gaps 可复算。查询结果仍须结合当前源码、测试与运行证据解释。

## 标准流程

1. Intake：解析 project root、refs、可选 scan filters、excluded/no-touch 与 artifact root。
2. Profile / plan：读取或提议项目画像，生成 scan plan；当前任务无需额外授权即可继续。
3. Scan / extract：只在允许范围内生成 file manifest、fingerprints 与 structure candidates。
4. Build：定义 node/edge/evidence/confidence 规则，构建候选图；candidate 仍是未验证。
5. Review：校验 referential integrity、证据、边界、freshness 与 raw-evidence links。
6. Query：运行 node、impact、behavior、upstream/downstream、tests、gaps 查询。
7. Semantic mapping：把代码结构映射到 UI、API、service、data、device、external system 与业务行为候选。
8. Impact handoff：把 changed-node 与 affected tests/gaps 交给 change-impact/test gate，不能替代它们。
9. Result validation：运行图谱 validator/freshness gate，输出可复算事实、证据链接、缺口和残余风险；长期知识仅生成 proposal。

## 输出合同

最小报告包含：

```yaml
scope_and_boundaries:
graph_freshness:
nodes_edges_summary:
deterministic_queries:
bounded_query_receipt:
evidence_provenance:
confidence_distribution:
candidate_findings:
verified_findings:
test_and_verification_gaps:
artifact_links:
residual_risks:
```

前端源码拓扑是本 skill 的内建确定性能力；每个 page/component candidate 必须绑定至少一个
可解析 evidence reference。页面/控件的业务语义和 click path 由
`wuyong-business-map` 治理。Verification Gate 和 Artifact Provenance 按需消费结果，本 skill
不复制其 authority。高风险独立 Review 的触发条件只以
`../wuyong-task-wizard/internal-modules/wuyong-verification-gate/MODULE.md` 为事实源。

## 按需读取与验证

分支规则只有在对应条件成立时，才按 `../registry/context-pointers.json` 中本 Skill 的
`load_when` 选择单个 reference；不得启动时 read-all。

版本历史与架构叙事统一见 `../README.md` 与 `../WUYONG_SKILL_CLUSTER.md`。

```bash
python3 wuyong-code-map/scripts/code_map.py validate --input wuyong-code-map/selftests/合成代码地图示例.json --format json
python3 scripts/run_code_map_full_flow_selftest.py
python3 scripts/run_code_map_review_update_diff_selftest.py
python3 wuyong-code-map/scripts/unified_graph_selftest.py
bash wuyong-code-map/scripts/self-test.sh
```
