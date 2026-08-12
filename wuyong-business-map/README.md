# wuyong-business-map

`wuyong-business-map` 是项目 Business Map 的唯一 admission/write authority。它同时支持显式知识库建设和日常任务中的知识晋升，并治理 source、claim、ontology、entity、relationship、Knowledge Page、CONTEXT、freshness 与验证缺口。

它不绑定具体行业、产品、仓库、客户、公司或知识库路径。目标知识库的正文格式可以是 HTML、Markdown 或混合格式；结构化产物可以使用 JSON、JSONL、YAML、CSV 或 SQLite，并由目标知识库配置决定。

## 何时路由

`wuyong-task-wizard` 在知识库维护、公开资料入库、内部资料入库、代码证据转业务知识、系统证据转知识、图谱刷新、文档生成、验证缺口审查和知识质量审计时，可以按需路由到本 skill。用户显式点名 `wuyong-business-map`、业务地图或业务知识图谱时，也可以直接加载本 skill；它不新增 task-wizard 主菜单项。

## 默认联网策略

默认允许联网搜索公开资料，用于业务地图、业务知识图谱、外部对象、竞品、产品、行业、法规、标准、公开文档和公开网页的背景分析。联网结果必须登记为 source 或 source proposal，并用 `source_id` 支撑后续 claim。登录态、cookie、付费墙、内部系统、私有仓库、客户资料和 restricted source 不属于默认联网范围。

用户明确要求离线、禁止搜索、限定站点或排除站点时，以用户边界为准。没有来源的参数、兼容性、性能、成本、限制和承诺只能标记为 review_required / unverified。

## Understand-Anything 边界

本 skill 不安装、不调用、不复制、不 vendor Understand-Anything。Understand-Anything 只作为 no-vendor 外部参考来源。

可吸收的是通用图谱思想：代码、文档和知识库都可以投影为 graph；source、knowledge page、ontology、index / log 分层；deterministic manifest 先行；graph 必须做 referential validation；guided tour / explorer 只是投影，不是事实源。

## 目标知识库配置

分析请求可以只生成配置草案。用户明确要求初始化、生成、更新或维护知识库时，当前任务直接授权项目内知识库写入；优先使用项目配置或唯一现有 manifest/config，没有候选时由 `scripts/business_kb_bootstrap.py` 初始化 `.business-map`，无需第二次确认。配置包含：

- `target_kb.root`
- source registry、claim map、ontology、nodes、edges、graph manifest 路径
- claim/source/knowledge index、changelog、verification gap index
- public / internal / raw artifact policy
- 业务对象、产品、服务、软件、设备、流程、场景、外部对象和文档类型范围

仓库外 root 只有在用户当前请求给出目标路径时才能使用；多个同等可信 root 无法自动判断时才询问。缺 source registry、ontology 或 graph manifest 时自动创建兼容的最小空结构，不虚构 source 或 claim。

Bootstrap 固定创建 14 个 canonical 空结构/manifest/index 文件，逐文件 exclusive-create、不覆盖既有内容；同一进程发生异常时只回滚本次新建文件。Task Init 再以项目级 transaction 编排这些产物。进程崩溃仍可能留下可识别的部分 bootstrap，下一次运行会保留并补齐；这不是虚假的全文件系统原子提交。

## 典型任务命令

```text
使用 $wuyong-task-wizard，任务：维护一个业务知识库，使用 wuyong-business-map 只读检查 source / claim / graph。

使用 $wuyong-task-wizard，任务：把这批公开资料入库到当前项目业务知识库，自动初始化缺失的 registry 和 ontology。

使用 $wuyong-task-wizard，任务：刷新目标业务知识库的知识图谱并运行 validation。

使用 $wuyong-task-wizard，任务：基于目标知识库生成一份内部培训文档草稿，要求列出 source_id 和 claim_id。
```

## Knowledge Construction Lifecycle

`BUILD|MAINTAIN|PROMOTE|PROJECT` 是本 Skill 的 operation，不是新增 Skill。强模型负责从资料生成
`Knowledge Candidate Pack`，`scripts/business_map.py` 只编排 bootstrap、admission、增量 freshness、
projection 与 validation：

```bash
python3 wuyong-business-map/scripts/business_map.py build --repository-root . --candidate-pack candidate.json --format json
python3 wuyong-business-map/scripts/business_map.py promote --kb-root .business-map --candidate-pack candidate.json --format json
python3 wuyong-business-map/scripts/business_map.py maintain --kb-root .business-map --source-state source-state.json --format json
python3 wuyong-business-map/scripts/business_map.py project --kb-root .business-map --format json
```

Candidate 不是事实。只有 Business Map admission 可以给出
`ADMIT|SUPERSEDE|CONFLICT|REVIEW_REQUIRED|REJECT` 并修改 canonical artifacts。Business Knowledge
保持 read-only，只把 research proposal 转成 Candidate Pack；Code Map 静态证据不能自行升级为业务或
运行事实。Knowledge Page 与 lightweight CONTEXT 都是绑定 claim/source digest 的 projection。

## 最低验证命令

```bash
python3 wuyong-business-map/scripts/business_kb_bootstrap.py --repository-root . --format json
python3 wuyong-business-map/scripts/business_kb_validate.py --kb-root wuyong-business-map/selftests/fixtures/minimal-business-kb --format json
bash wuyong-business-map/selftests/run-selftest.sh
```

Windows：

```powershell
py -3 wuyong-business-map\scripts\business_kb_validate.py --kb-root wuyong-business-map\selftests\fixtures\minimal-business-kb --format json
powershell -ExecutionPolicy Bypass -File wuyong-business-map\selftests\run-selftest.ps1
```

## 输出边界

- 分析/建议请求默认输出 proposal；明确初始化/更新/维护任务直接写入已解析的项目内知识库。
- 公开输出不能使用 internal_only / restricted source。
- 参数、能力、兼容性、限制、成本和承诺必须能追溯到 source_id。
- 静态代码证据不能写成 runtime_verified。
- 未经业务验证不能写成 business_verified。
- 未经硬件 / 环境 / 集成验证不能写成 hardware_verified。
- raw logs、PDF 原文、截图、trace、录屏、二进制材料和大型 JSON dump 不写入长期正文。

## Unified Graph IR adapter

Business Map 通过 `scripts/business_graph_ir_adapter.py` 与 internal Runtime 的 canonical Unified
Graph IR 交换关系。IR 是 non-authoritative projection：source registry、claim-source map 和目标
ontology 继续是事实与类型 authority。

- canonical business identity 与 alias 分离，alias / `same_as` / identity conflict 均需 evidence；
- `observed_at`、`valid_from`、`valid_to` 保留历史语义，查询时点不删除 canonical 历史事实；
- Business ↔ Code/System bridge 必须同时验证对端 node 和 Business source/claim evidence；
- legacy node/edge 的未知字段保留在 adapter extension，支持稳定 round-trip；
- 不因 alias 文本相同、latest timestamp 或单条静态代码候选自动合并 identity。

## 仍可扩展的适配

SQLite graph/claim、guided tour 和 public/internal 文档 dry-run 仍属于未来 adapter/projection；它们
不得改变 Source→Candidate→Admission→Canonical Knowledge 的 authority chain。
