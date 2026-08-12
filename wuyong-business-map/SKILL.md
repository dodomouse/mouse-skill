---
name: wuyong-business-map
description: 业务知识治理：维护 source registry、claim-source、ontology、graph、验证缺口与可追溯文档，默认检索公开资料。
---

# wuyong-business-map

## 定位

`wuyong-business-map` 是根级可发现的领域能力，用于任意业务知识库的来源、claim、ontology、graph、knowledge page、验证缺口和文档治理。它不绑定行业或项目，不接管 workflow、任务 lifecycle、Policy Decision 或 Verification Gate。

公开任务仍由 `$wuyong-task-wizard` 接收。分析、建议或审计请求可以只输出 proposal；用户明确要求初始化、生成、更新或维护业务知识库时，该任务本身授权必要的项目内扫描和写入，不再索取 `TARGET_KB_ROOT`、allowed paths 或第二份写入确认。目标 root 依次从用户给出的路径、项目配置、唯一现有 manifest/config 或项目默认 `.business-map` 确定；只有多个候选同等可信且会产生不同业务结果时才询问。

## 公开资料与 No-vendor

默认允许联网搜索公开资料，范围只限用户指定业务域、公司、产品、标准、法规或外部对象。用户要求离线、限定/排除站点时，以用户边界为准。

每个公开来源进入 source registry / proposal，至少记录：

```yaml
source_id:
title:
source_type:
source_scope: public | internal | restricted
url:
owner_or_vendor:
published_at:
captured_at:
usage_scope: public_output_allowed | internal_only | reference_only | do_not_quote
evidence_level:
review_status: draft | review_required | reviewed | deprecated | conflict
fetch_status: fetched | partial | failed | local_read | manual_input | unknown
```

参数、能力、兼容性、性能、成本、限制、承诺、法规与标准结论必须经过 claim-source 映射。无法确认的 claim 标记 `review_status: review_required`；public 输出不得引用 `usage_scope: internal_only`、`source_scope: restricted`、`fetch_status: failed` 或未授权 source。

No-vendor：外部项目、网页、文章与工具只进入 source metadata、short summary、claim/adoption matrix；不得复制第三方源码、长正文、prompt、dashboard、plugin metadata、安装器、私有格式或受限内容。dashboard/explorer 只是投影，不是事实源。

External Reference Intake 已合入本 skill。`scripts/external_reference_validate.py` 复用 canonical
source/claim linters，并只对 adoption extension 与 No-vendor 边界增加确定性校验；不再加载独立 intake module。

## 输入与边界

最小目标配置：

```yaml
target_kb:
  root:
  name:
  source_registry_path:
  claim_map_path:
  ontology_path:
  nodes_path:
  edges_path:
  graph_manifest_path:
  changelog_path:
  public_output_policy:
  internal_output_policy:
business_scope:
  objects: []
  products: []
  services: []
  processes: []
  scenarios: []
  external_entities: []
```

- 明确初始化或维护任务缺 `target_kb.root` 时，使用唯一现有配置；没有配置则使用项目内 `.business-map`。
- 缺 source registry、ontology 或 graph manifest 时，运行 `scripts/business_kb_bootstrap.py` 创建兼容的最小空结构，再继续证据采集；bootstrap 不虚构 claim、source、node 或 edge。
- Bootstrap 对 14 个 canonical 文件采用 non-overwrite 与进程内 rollback；Task Init 提供项目级 transaction。崩溃后残留由下一次幂等补齐，不宣称跨进程全文件系统原子性。
- 普通项目内写入由当前任务授权，不建立独立 Policy confirmation；仓库外未指定路径、`no_touch`、secret 与未请求外部高风险仍由统一 Policy 阻断。
- raw log、PDF 原文、截图、trace、录屏、二进制与大 JSON 只进 ARTIFACT_ROOT；长期正文只保留治理后的内容与 links。
- commit/push/publish 必须回到 task-wizard 显式 publish gate。

## 治理模型

source 是出处，claim 是可审查陈述，ontology 定义类型与关系，knowledge page 是解释层，graph 是派生索引。graph 不替代 source/claim 链。

关键不变量：

- 每个确定 claim 有合法 `source_id` 与 usage scope；
- partial source 支撑的 claim 必须 review_required；
- source/claim/node/edge 引用完整；
- internal/public 边界可复算；
- 静态代码候选不能写成运行验证；
- 未经业务、硬件、环境或集成验证的结论进入验证缺口；
- TODO、stub、mock、fixture 与销售表达不能伪装成正式能力或技术事实。

跨 Code Map、Business Map 与其他领域交换关系时使用 internal Runtime 的 canonical Unified Graph IR。
它只承载可验证的关系投影，不成为新的 source/claim authority：Business source registry 与 claim map
仍是业务事实链。Business identity、alias、`same_as`、identity conflict、temporal interval 和
cross-domain bridge 必须保留可解析 evidence；alias 重名或冲突不得按 recency 自动合并。静态代码
bridge 仍保持 `static_code_evidence`，不能提升为 runtime/business verified。
存在显式 `canonical_key` 时，Business entity stable ID 只由 namespace、type 与 canonical key
派生；legacy ID 仅用于兼容投影/round-trip。相同 canonical identity 的多条 legacy 主张必须
fail closed，不能按输入顺序静默覆盖。

## 任务与流程

适用 task 包括 kb bootstrap、public/internal source ingest、code/system evidence translation、claim/source review、ontology update、graph build/validate、document generation、verification-gap review、external-entity review、quality audit 与 index rebuild。

标准流程：

1. Resolve：识别 target config、root 与 repository boundary；明确写任务缺配置时自动选择唯一 root 或项目默认 root并 bootstrap。
2. Source preflight：检查 source registry 字段、状态、usage scope 与可访问性。
3. Claim review：建立 claim-source map、冲突与 review_required 列表。
4. Evidence translation：区分公开、内部、代码静态、系统运行、业务与环境证据。
5. Ontology/page：先审 schema，再生成或更新解释层；页面中的确定陈述必须可追溯。
6. Graph build：从 source、claim、page、ontology 与 index 派生 nodes/edges/manifest。
   需要跨领域交换时由 Business adapter 投影到 Unified Graph IR；legacy business graph round-trip
   保留原始字段与 identity provenance。
7. Graph validate：检查 JSONL、类型、引用、来源追溯、权限边界与 manifest 覆盖。
8. Context projection：Map/ontology 更新或显式 refresh/check 时按下方 pointer 生成/校验 Agent Language Pack。
9. Document/output：列出 sources、claims、review_required、excluded content 与验证缺口。
10. Result validation：运行 source/claim/graph validator，按真实结果给出 `pass|partial|blocked|unverified`、证据链接和 residual risk。

前端业务映射同样由本 skill 治理。Code Map 提供 route/page/component/control 的源码候选；本
skill 使用 `wuyong-frontend-business-semantics/v1` 记录控件业务含义、业务对象、预期结果、手册/测试
映射和带 `navigation_path` 的 click paths。右键、context menu、secondary click 与桌面 hotkey
只记录真实业务语义；普通输入授权由当前页面操作任务提供，不在 Business Map 内建立 GUI Policy。

## 状态与输出

- `pass`：实际验证命令通过，关键引用与权限边界完整。
- `partial`：仍有 review_required、partial source 或验证缺口。
- `blocked`：仓库边界、明确 `no_touch`、secret 边界或无法自动消解的同可信 root 歧义。
- `unverified`：未运行验证命令或 evidence 不足。
- `failed`：解析、引用、公开输出权限或关键结构不合法。

最终交付包含目标配置状态、task type、读写范围、source/claim/ontology/graph/gap 结果、生成/建议文件、验证命令、residual risk、next action，以及是否访问或修改外部知识库。

## 组合与按需读取

`wuyong-code-map` 提供代码结构和前端源码拓扑候选；Artifact Provenance、Policy 与 Verification
按需消费结果。本 skill 不复制这些能力的 authority，也不加载已删除的 frontend/external facade。

需要细则时读取 `references/source-registry-rules.md`、`references/claim-source-rules.md`、`references/ontology-rules.md`、`references/graph-build-rules.md`、`references/graph-validation-rules.md`、`references/verification-gap-rules.md`、`references/output-format-policy.md`、`references/external-reference-intake.md`、`references/frontend-business-semantics.md`。

Map/ontology 更新或显式 projection refresh/check 时，读取 `references/context-projection-rules.md`；其他 branch 不加载。

版本历史与架构叙事统一见 `../README.md` 与 `../WUYONG_SKILL_CLUSTER.md`。

```bash
python3 wuyong-business-map/scripts/business_kb_bootstrap.py --repository-root . --format json
python3 wuyong-business-map/scripts/business_kb_validate.py --kb-root wuyong-business-map/selftests/fixtures/minimal-business-kb --format json
bash wuyong-business-map/selftests/run-selftest.sh
```
