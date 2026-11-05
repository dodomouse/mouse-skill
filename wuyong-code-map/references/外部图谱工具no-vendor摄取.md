# 外部图谱工具 no-vendor 摄取

## 摄取对象

- 外部项目：Understand Anything
- 上游仓库：`https://github.com/Egonex-AI/Understand-Anything.git`
- 本地只读来源：`/Users/wuyong/workspace/Understand-Anything`
- 摄取日期：2026-06-11
- 摄取方式：只读取 README、中文 README、`package.json` 和仓库 remote 元信息；未复制、改写或引用外部源码。

## 边界

本文件只记录来源、摘要、claim map、采纳 / 拒绝决策和本地改写建议。不得把 Understand Anything 的源码、插件入口、安装脚本、dashboard 实现、agent prompt、数据结构原文或文档长段落复制进本仓库。

`wuyong-code-map` 的本地实现必须继续遵守：

- 使用本工程的 code-map、scan-plan 与显式来源文件；外部图谱只进入候选接收流程。
- 仅在用户明确请求或 Wizard 已授权的开发增量范围内扫描；不因参考外部工具而扩大扫描。
- 不安装 tree-sitter、前端框架、LLM agent 依赖或插件平台依赖。
- 不生成 post-commit hook，不自动更新 git graph。
- 不把外部 claim 当成已验证事实。
- 不把静态候选边提升为已验证。

## 来源摘要

Understand Anything 在公开 README 中描述了一个面向代码库、知识库和文档的交互式知识图谱工具。它强调多平台插件入口、项目分析管线、知识图谱 dashboard、搜索、guided tours、diff impact、业务领域视图和可分享 graph。

这些内容对 `wuyong-code-map` 有参考价值的是产品形态和输出体验，不是实现方式。`wuyong-code-map` 的吸收方向应保持 deterministic、离线、无依赖、显式输入和证据边界优先。

## Claim Map

| claim_id | 上游 claim 摘要 | 来源 | 证据状态 | 对本地的意义 |
| --- | --- | --- | --- | --- |
| UA-C1 | 图谱可以作为代码库结构探索入口，节点支持搜索和关系查看。 | README / zh-CN README | 上游自述，未在本仓验证 | 可吸收为 explorer data projection 和静态 dashboard 输出目标。 |
| UA-C2 | guided tour 可以按依赖或架构顺序引导学习。 | README / zh-CN README | 上游自述，未在本仓验证 | 可改写为基于现有边的确定性 walkthrough，不引入 LLM 生成。 |
| UA-C3 | diff impact 能帮助理解变更影响面。 | README / zh-CN README | 上游自述，未在本仓验证 | 已与 V0.4 diff-to-node 候选和 V0.2 impact 查询方向一致，只保留候选语义。 |
| UA-C4 | graph 可以提交或分享给团队，减少重复分析。 | README | 上游自述，未在本仓验证 | 可吸收为 share pack manifest，但不能默认写项目目录或建议自动提交。 |
| UA-C5 | 上游使用插件、多 agent、静态分析和 LLM 语义增强组合。 | README / package metadata | 上游自述，未在本仓验证 | 不吸收实现栈，只记录设计差异。 |
| UA-C6 | dashboard 可以本地打开并交互查看图谱。 | README / zh-CN README | 上游自述，未在本仓验证 | 本地只做无外部依赖的静态 HTML，不复刻 UI 或源码。 |

## 采纳决策

| 本地主题 | 决策 | 本地改写 |
| --- | --- | --- |
| explorer data | 采纳 | 从 `code-map.json` 投影为 `explorer-data.json`，只保留节点、边、证据摘要、计数和过滤器。 |
| dashboard export | 采纳 | 生成单文件静态 HTML，内嵌本地 explorer data，不加载远程资源。 |
| guided tour | 采纳 | 基于 `业务行为`、`接口端点`、`服务方法` 等节点做确定性边遍历，输出 Markdown / JSON。 |
| share pack | 采纳 | 生成 manifest、README、explorer data、dashboard 和 guided tour，明确不包含 raw evidence。 |
| multi-agent scanner | 拒绝 | 保留现有 scan-plan / static graph builder 边界，不引入外部 agent 管线。 |
| tree-sitter / dashboard app dependency | 拒绝 | 本仓不安装依赖；静态脚本只使用 Python 标准库。 |
| post-commit auto update | 拒绝 | 不自动改 git hook，不默认 commit/push graph。 |
| 外部源码 / plugin installer | 拒绝 | 只记录来源和摘要，不 vendor。 |

## 本地改写建议

1. 新增 `export_explorer_data.py`，把现有 code-map JSON 转换为 explorer 友好的稳定 JSON。
2. 新增 `export_dashboard_html.py`，从 code-map JSON 或 explorer data 生成静态 HTML dashboard。
3. 新增 `guided_tour.py`，从图谱边生成确定性导览，不做 AI 推断。
4. 新增 `build_share_pack.py`，组装可分享目录，并生成不含 raw evidence 的 manifest。
5. 新增模板，便于人工审查 no-vendor intake、dashboard 导出、guided tour 和 share pack。

## 未采纳项

- 不复刻 Understand Anything 的命令体系。
- 不复刻任何前端组件、样式、布局或交互实现。
- 不复制 `.understand-anything` 数据格式。
- 不吸收安装脚本、插件 metadata、自动更新 hook 或平台适配逻辑。
- 不把外部项目宣传性 claim 作为 `wuyong-code-map` 的能力证明。

## 审查提示

后续若继续参考 Understand Anything 或类似工具，必须重新补充 claim map，并明确每个 claim 的本地采纳 / 拒绝状态。没有本地验证命令或人工证据的内容，只能标记为上游自述或本地设计建议。

## 2026-11-05 复核

正式发布仍为 [v2.9.0](https://github.com/Egonex-AI/Understand-Anything/releases/tag/v2.9.0)。
上次观察提交 `f2d0164f72fe678805c34245a6df36acededfebd` 后新增 8 个提交。
本次固定观察 `4e6d3299017a7432da15957874992837a315c5b4`；
[比较记录](https://github.com/Egonex-AI/Understand-Anything/compare/f2d0164f72fe678805c34245a6df36acededfebd...4e6d3299017a7432da15957874992837a315c5b4) 可复核变化。

| 变化 | 本地决策 | 依据 |
| --- | --- | --- |
| Python 相对导入漏项修复 | 原生实现适用部分 | AST 提取器保留点号、相对目录、导入名称；回归覆盖 `from . import` 和父包导入 |
| Makefile 赋值误判目标修复 | 不采纳 | 本地没有 Makefile 解析器 |
| 其他元数据与协作配置 | 不采纳 | 不属于本地确定性图谱能力 |

相对模块仍为未解析候选，不读取或执行导入目标。
本轮没有安装 Understand Anything，也没有复制其源码。
本地采用上述修复不表示本地已实现上游的跨文件包解析。
