# wuyong-business-map

`wuyong-business-map` 是一个根级业务地图 / 业务知识图谱 skill，用于联网检索公开业务资料，并治理任意业务知识库的 source registry、claim-source 映射、ontology、知识页面、知识图谱、验证缺口、外部对象公开资料边界、证据转译和文档生成规则。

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

从 `templates/target-kb-config-template.yml` 复制配置草案到用户授权的目标知识库或任务 proposal 中，填写：

- `target_kb.root`
- source registry、claim map、ontology、nodes、edges、graph manifest 路径
- claim/source/knowledge index、changelog、verification gap index
- public / internal / raw artifact policy
- 业务对象、产品、服务、软件、设备、流程、场景、外部对象和文档类型范围

没有 `target_kb.root` 时，本 skill 只输出 plan / proposal，不扫描或写入外部知识库。

## 典型任务命令

```text
使用 $wuyong-task-wizard，任务：维护一个业务知识库，使用 wuyong-business-map 只读检查 source / claim / graph。

使用 $wuyong-task-wizard，任务：把这批公开资料入库到目标业务知识库，先生成 proposal，不直接写。

使用 $wuyong-task-wizard，任务：刷新目标业务知识库的知识图谱，先 plan-only，输出 validation report。

使用 $wuyong-task-wizard，任务：基于目标知识库生成一份内部培训文档草稿，要求列出 source_id 和 claim_id。
```

## 最低验证命令

```bash
python3 wuyong-business-map/scripts/business_kb_validate.py --kb-root wuyong-business-map/selftests/fixtures/minimal-business-kb --format json
bash wuyong-business-map/selftests/run-selftest.sh
```

Windows：

```powershell
py -3 wuyong-business-map\scripts\business_kb_validate.py --kb-root wuyong-business-map\selftests\fixtures\minimal-business-kb --format json
powershell -ExecutionPolicy Bypass -File wuyong-business-map\selftests\run-selftest.ps1
```

## 输出边界

- 默认输出 plan、proposal、validation report 或 patch plan。
- 公开输出不能使用 internal_only / restricted source。
- 参数、能力、兼容性、限制、成本和承诺必须能追溯到 source_id。
- 静态代码证据不能写成 runtime_verified。
- 未经业务验证不能写成 business_verified。
- 未经硬件 / 环境 / 集成验证不能写成 hardware_verified。
- raw logs、PDF 原文、截图、trace、录屏、二进制材料和大型 JSON dump 不写入长期正文。

## 后续版本计划

- 增加更严格的目标知识库配置 schema。
- 增加 SQLite graph / claim adapter proposal。
- 增加 guided tour 草案生成器。
- 增加 public/internal 文档生成 dry-run 对比。
- 增加 graph manifest 新鲜度和增量变更检查。
