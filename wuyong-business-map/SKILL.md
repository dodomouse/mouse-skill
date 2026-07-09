---
name: wuyong-business-map
description: 业务地图/业务知识图谱：默认联网检索公开资料，治理 source registry、claim-source、ontology、graph、验证缺口和文档生成。
---

# wuyong-business-map

## 定位

`wuyong-business-map` 是根级可发现 skill，用于管理任意业务知识库的来源、claim、ontology、知识页面、业务知识图谱、验证缺口、文档生成和长期维护规则。它不绑定具体行业、产品、仓库、客户、公司或知识库路径。

公开任务入口仍只有 `$wuyong-task-wizard`；当用户显式点名 `wuyong-business-map`、业务地图、业务知识图谱、业务知识库治理或公开资料入库时，Codex 可以按 skill 触发加载本能力，但它不作为 direct public task entry，也不新增 task-wizard 主菜单项。

本 skill 默认只输出 plan、proposal、validation report 或 patch plan。只有用户明确提供目标知识库配置并授权写入 `TARGET_KB_ROOT` 或等价 allowed path 时，才允许修改目标知识库。

## 默认联网策略

默认允许联网搜索公开资料，用于业务地图、业务知识图谱、外部对象、竞品、产品、行业、法规、标准、公开文档和公开网页的背景分析。默认联网只覆盖公开可访问资料，不包含登录态、cookie、付费墙、内部系统、私有仓库、客户资料或 restricted source。

联网检索必须满足：

- 只围绕用户任务中的业务域、产品、公司、关键词、外部对象或目标知识库范围检索。
- 公开资料必须进入 source registry 或 source proposal，至少记录 title、url、publisher、retrieved_at / captured_at、published_at（如可得）、access_scope、usage_scope 和 source_id。
- claim、参数、兼容性、性能、成本、限制、承诺、法规或标准结论必须能追溯到 source_id；无法确认时标记 review_required / unverified。
- No-vendor 仍然生效：不得复制第三方源码、长正文、dashboard、prompt、plugin metadata、安装器、私有数据格式或受限内容。
- 公开输出不能引用 internal_only、restricted、failed 或未授权 source。
- 用户明确要求离线、禁止搜索、限定站点或排除站点时，以用户边界为准。

## 触发场景

- 用户要求维护业务知识库、刷新知识图谱、检查 source registry、检查 claim-source 映射或生成知识质量审计。
- 用户要求把公开资料、内部资料、代码证据或系统运行证据转成可治理的业务知识。
- 用户要求生成使用手册、培训材料、方案文档、交付文档、外部对象公开资料对比或图谱导览，并要求列出 source / claim。
- 用户要求检查运行验证、业务验证、硬件 / 环境 / 集成验证缺口。

## 不触发场景

- 普通网页摘要、临时问答、无知识治理目标的写作。
- 安装、调用、复制或 vendor Understand-Anything 或其他第三方源码。
- 用户要求直接生成没有来源的参数、能力、兼容性、性能、成本、限制或承诺。
- 没有目标知识库配置且用户只要求一次性内容创作。

## 输入要求

上游 task-wizard 或用户应提供目标知识库配置。通用输入模型如下：

```yaml
target_kb:
  root: ""
  name: ""
  domain_name: ""
  primary_language: "zh-CN"
  narrative_format: "html | markdown | mixed"
  structured_formats:
    - json
    - jsonl
    - yaml
    - csv
    - sqlite
  index_paths: []
  source_registry_path: ""
  claim_map_path: ""
  ontology_path: ""
  nodes_path: ""
  edges_path: ""
  graph_manifest_path: ""
  changelog_path: ""
  artifact_policy: "raw-artifact-outside-narrative"
  public_output_policy: ""
  internal_output_policy: ""

business_scope:
  business_objects: []
  products: []
  services: []
  software: []
  devices: []
  processes: []
  scenarios: []
  external_entities: []
  document_types: []
```

- 没有 `target_kb.root` 时，只能输出 plan / prompt / proposal，不得扫描或写入目标知识库。
- 没有 `source_registry_path` 时，只能建议创建来源登记，不得写 claim。
- 没有 `ontology_path` 时，只能使用默认通用 ontology 草案，不得覆盖目标 schema。
- 没有写入授权时，所有产出都是 proposal。

## 目标知识库配置

目标知识库可以使用 HTML、Markdown 或混合正文格式；结构化产物可以使用 JSON、JSONL、YAML、CSV 或 SQLite。目录结构由 `target-kb-config.yml` 或用户输入决定，本 skill 不假设唯一目录布局。

关键逻辑文件包括 source registry、claim map、ontology、nodes、edges、graph manifest、claim/source/knowledge index、changelog、todo/questions、conflict log 和 verification gap index。缺少关键文件时，先输出 bootstrap proposal。

## 路径边界

- 没有 `TARGET_KB_ROOT` 或 `target_kb.root` 时，不访问任何外部知识库。
- 读取目标知识库前必须确认 root 在用户授权范围内。
- 写入目标知识库前必须经过 Policy Decision，且路径必须在 allowed paths 内。
- raw logs、PDF 原文、截图、trace、录屏、二进制材料和大型 JSON dump 不写入长期正文。

## 权限边界

- 默认联网检索公开资料、默认只读、默认 proposal-first。
- 公开资料入库只能使用允许公开使用的来源；内部资料默认 internal-only。
- 公开输出不得引用 `internal_only` 或 `restricted` source。
- commit / push / publish 不属于本 skill 默认能力，必须走 task-wizard 的显式 publish gate。

## No-vendor 外部参考规则

外部项目、文章、工具和公开资料只能作为 source metadata、short summary、claim map、adoption matrix 和 no-vendor decision 进入本仓库。不得复制第三方源码、prompt、dashboard、plugin metadata、安装脚本、数据格式原文或长段内容。

## 与 Understand-Anything 的关系

Understand-Anything 只作为 no-vendor 外部参考来源。本 skill 不安装、不调用、不复制它。

只吸收以下通用思想：

- 代码、文档、知识库都可以投影为 graph；
- source、knowledge page、schema / ontology、index / log 应分层；
- deterministic scan 先生成 manifest，LLM 只补 implicit relationships；
- graph 必须做 referential validation；
- domain graph 可以从既有 graph 派生；
- guided tour 可以从 graph 和 index 生成；
- dashboard / explorer 只是投影，不是事实源。

本 skill 的落地数据格式以目标知识库自己的配置为准。不要创建 `.understand-anything/` 作为主格式。如用户以后需要兼容导出，只能输出 adapter / export proposal，不能替换目标知识库原生结构。

## 与现有 wuyong skills 的关系

- `wuyong-external-reference-intake`：用于外部文章、官网、PDF、报告、第三方工具或外部 repo 的 no-vendor intake。
- `wuyong-knowledge-router`：用于判断材料进入 context、artifact、knowledge proposal、discard 或 blocked。
- `wuyong-knowledge-distiller`：用于从 run summary / evidence manifest 提炼 verified / assumptions / not-knowledge。
- `wuyong-evidence-guardian`：用于 source、artifact、claim、验证证据边界。
- `wuyong-code-map`：用于代码证据、静态图谱、结构候选、影响链路，但不能把候选写成运行验证。
- `wuyong-frontend-business-map`：内部调度工具，用于把前端源码、页面控件、测试/手册材料和点击路径转成业务地图 / code-map 可消费的前端候选。
- `wuyong-policy-enforcer`：用于写文件、shell、git、knowledge write 前的 Policy Decision。
- `wuyong-verification-orchestrator`：用于验证矩阵和完成判定。
- `wuyong-change-impact-reviewer`：用于改动影响复核。

这些依赖是按需路由关系，本 skill 不复制它们的完整规则。

## 任务类型

```text
task_type:
  - kb_bootstrap
  - public_source_ingest
  - internal_doc_ingest
  - code_evidence_translation
  - system_evidence_translation
  - claim_review
  - source_review
  - ontology_update
  - graph_build
  - graph_validate
  - document_generate
  - verification_gap_review
  - external_entity_public_source_review
  - kb_quality_audit
  - kb_index_rebuild
  - kb_closeout
```

通用触发示例：

- 用户说“把这批公开资料入库” -> `public_source_ingest`
- 用户说“把内部手册整理进知识库” -> `internal_doc_ingest`
- 用户说“把代码分析结果转成业务知识” -> `code_evidence_translation`
- 用户说“把运行日志里的稳定结论提炼出来” -> `system_evidence_translation`
- 用户说“刷新知识图谱” -> `graph_build`
- 用户说“检查 claim 是否都有来源” -> `claim_review`
- 用户说“生成使用手册” -> `document_generate`
- 用户说“检查运行验证缺口” -> `verification_gap_review`
- 用户说“重建索引” -> `kb_index_rebuild`

## 标准流程

### Phase 0：识别目标知识库配置

读取用户输入、`TARGET_KB_ROOT` 和目标配置。没有 root 时停止在 plan/proposal；有 root 但缺少关键路径时输出 bootstrap proposal。

### Phase 1：来源与 claim 预检

检查 source registry 是否存在、source 字段是否完整、claim 是否有 source_id、source 是否可用于对应输出范围。没有 source registry 时不得新增确定 claim。

### Phase 2：资料入库或证据转译

公开资料走 no-vendor intake；内部资料默认 internal-only；代码和系统证据必须标明静态、运行、业务、硬件 / 环境 / 集成验证状态。无法验证的内容进入 verification gap。

### Phase 3：知识页面更新

知识页面是解释层，不是唯一事实源。页面中的确定结论必须能追溯到 claim 和 source；review_required 内容不得写成正式确定结论。

### Phase 4：图谱构建

从 source、claim、knowledge page、ontology 和 index 派生 nodes / edges / graph manifest。Graph 是派生物，不替代 source 和 claim 链。

### Phase 5：图谱验证

执行 JSONL 解析、节点/边类型、引用完整性、Source/Claim 可追溯、failed/partial source 降级、public/internal 边界、manifest 覆盖等检查。

### Phase 6：文档生成或报告生成

根据目标配置生成文档草案或报告。文末必须列出 sources、claims、review_required 和 excluded_content；公开输出不能引用 internal-only / restricted source。

### Phase 7：质量复核与 closeout

运行脚本验证，生成质量审计、验证缺口和长期维护建议。完成声明必须区分 pass / partial / blocked / unverified。

## 输出模式

- `plan`：缺少 root、授权或关键配置时使用。
- `proposal`：建议新增 source、claim、ontology、page、graph 或 doc 时使用。
- `validation_report`：检查现有知识库质量时使用。
- `patch_plan`：准备写入目标知识库前说明文件、范围、回滚和验证。

## 失败 / partial / blocked / unverified 判定

- `failed`：脚本解析失败、引用断裂、公开输出越权或关键数据不合法。
- `partial`：可产出草案，但存在 review_required、partial source 或未覆盖的验证缺口。
- `blocked`：缺少 root、缺少授权、缺少 source registry、路径越界或需要人工确认。
- `unverified`：没有实际运行验证命令或证据不足。

## 按需读取 references

- scope / layout：`business-knowledge-scope.md`、`target-kb-layout-contract.md`
- no-vendor：`understand-anything-adoption-notes.md`
- source / claim：`source-registry-rules.md`、`claim-source-rules.md`
- ontology / graph：`ontology-rules.md`、`graph-build-rules.md`、`graph-validation-rules.md`
- output / docs：`document-generation-rules.md`、`output-format-policy.md`
- verification：`verification-gap-rules.md`、`quality-review-checklist.md`
- external/code evidence：`external-entity-public-source-rules.md`、`code-and-system-evidence-rules.md`
- routing：`task-type-routing.md`

## 可运行脚本

- `scripts/business_kb_inventory.py`
- `scripts/business_source_lint.py`
- `scripts/business_claim_lint.py`
- `scripts/business_graph_validate.py`
- `scripts/business_gap_lint.py`
- `scripts/business_build_skeleton_graph.py`
- `scripts/business_kb_validate.py`

所有脚本只使用 Python 标准库，支持 `--format json`。

## 最低验证

```bash
python3 wuyong-business-map/scripts/business_kb_validate.py --kb-root wuyong-business-map/selftests/fixtures/minimal-business-kb --format json
bash wuyong-business-map/selftests/run-selftest.sh
```

Windows：

```powershell
py -3 wuyong-business-map\scripts\business_kb_validate.py --kb-root wuyong-business-map\selftests\fixtures\minimal-business-kb --format json
powershell -ExecutionPolicy Bypass -File wuyong-business-map\selftests\run-selftest.ps1
```

## 反合理化规则

- 没有来源的参数、能力、兼容性、性能、成本、限制、承诺，不得写成事实。
- 静态代码证据不得写成运行验证。
- 未经业务验证的结论不得写成业务已验证。
- 未经硬件 / 环境 / 集成验证的结论不得写成真实环境已验证。
- 销售表达不能伪装成技术事实。
- dashboard / explorer 视图不能成为事实源。

## 红旗

- claim 没有 source_id。
- failed source 支撑确定 claim。
- partial source 支撑的 claim 不是 review_required。
- public 输出引用 internal_only 或 restricted source。
- TODO / stub / mock / fixture 被写成正式能力。
- 外部对象资料被写成主观优劣判断或推断成本方能力。
- raw evidence 被写入长期正文。

## 验证证据

完成报告必须列出实际运行的脚本、结果、失败原因和未验证项。不得声称验证了未运行的命令。

## 最终交付格式

最终交付应包含：目标知识库配置状态、任务类型、读写范围、source / claim / graph / gap 检查结果、生成或建议的文件、验证命令结果、residual risk、下一步建议，以及是否访问或修改了外部知识库。
