# Provider 路由

用户只表达稳定的 Wuyong 目标，Wizard 负责选择 Provider：理解工程和建图优先 Graphify，以 CodeGraph
补充精确符号；改动审查优先 code-review-graph，以 CodeGraph 补充上下文；定位缺陷优先 CodeGraph；
图形由 Diagram Designer（图形规格与交付组件）通过 Archify 完成。每项能力只选择一个主要 Provider，
必要时至多增加一个结构交叉检查 Provider，不无条件建立三套完整索引。

Provider Hub 是内部运行库，不创建 session、范围、恢复或完成状态。普通任务不联网安装或升级。
网页读取和 CDP 交互优先 Moli；明确浏览器或现有登录态优先宿主。缺失、失败或不支持时按
[browser](browser.md) 报告并回退已授权宿主。
Provider 缺失时保留 Code Map 内建扫描和模型读代码能力，并报告缺失能力；新图缺少 Archify 时直接
报告不可用，不以其他 renderer 冒充成功。

Wizard 的确定性路由结果为这些意图写入稳定的 `secondary_route_id`、`route_modifier`、只读项目上下文
以及交给 Provider Hub 的能力请求。Provider Hub 再按当前受管运行清单选择一个主要 Provider，并在
该能力确有需要时增加至多一个结构交叉检查 Provider。路由结果只准入已有 Wuyong Skill 和内部
Diagram Designer，不创建 Provider 品牌 Skill，也不建立第二套任务生命周期。

| 意图 | 内部路由 | 主要组合 |
|---|---|---|
| 理解工程 | `UNDERSTAND_PROJECT` | Code Map + Graphify + CodeGraph |
| 建立代码地图 | `BUILD_CODE_MAP` | Code Map + Graphify 候选 |
| 补充业务知识 | `BUILD_BUSINESS_KNOWLEDGE` | Business Knowledge + Business Map |
| 关联代码和业务 | `LINK_BUSINESS_AND_CODE` | Graphify + CodeGraph + 两张 Map |
| 审查本次改动 | `REVIEW_DELTA` | code-review-graph + CodeGraph + Maps |
| 全量审查 | `REVIEW_FULL` | Code Map + Graphify + CodeGraph + code-review-graph |
| 定位缺陷 | `REVIEW_TARGETED` / `BUG_HUNT` | Business Map + CodeGraph + Code Map + 运行证据 |
| 画图 | `DRAW_ARCHITECTURE` / `DRAW_BEHAVIOR` | Architecture/Maps + Diagram Designer + Archify |
| 架构差异 | `DRAW_ARCHITECTURE_DELTA` | Architecture snapshots + Archify compare |

| 网页读取 / 浏览器交互 | `browser_plan` | 受管 Moli fetch / serve-CDP |
