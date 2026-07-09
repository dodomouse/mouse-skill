---
name: wuyong-frontend-business-map
description: 内部前端业务地图调度工具：由 wuyong-business-map 或 wuyong-task-wizard 调度，把前端源码和业务材料转换为页面、控件语义、测试映射和点击路径模型。
---

# wuyong-frontend-business-map

`wuyong-frontend-business-map` 是内部前端业务地图调度工具，也是 `wuyong-code-map` 的前端适配层 / 专项 modeler。它不再作为根级公开 skill 或独立代码地图底座存在；统一图谱 schema、节点/边、证据、置信度、查询、dashboard、guided tour 和 share pack 均由 `wuyong-code-map` 负责。

本模块的职责是把前端源码、业务背景和测试/操作材料整理成 `wuyong-business-map` / `wuyong-code-map` 可消费的页面、路由、组件、控件、交互步骤、业务语义和测试映射候选，并继续提供 Codex / Playwright / agent-browser 可用的点击路径模型。公开入口仍然只有 `$wuyong-task-wizard` 和根级 `wuyong-business-map`，用户不需要记住或选择本模块名称。

## 优先入口

- 业务背景研究：`references/business-background-research.md`
- 前端源码分析：`references/frontend-source-analysis.md`
- 控件语义映射：`references/control-semantics.md`
- 点击路径建模：`references/click-path-model.md`
- 总报告模板：`templates/frontend-business-semantics-report-template.md`
- 控件语义表模板：`templates/control-semantics-table-template.md`
- 手册 / 测试用例映射模板：`templates/manual-testcase-mapping-template.md`
- 点击路径模型模板：`templates/click-path-model-template.md`
- 统一 code-map 图谱底座：`../../../wuyong-code-map/SKILL.md`
- 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`

## 核心约束

- 本模块只做前端专项提取、语义建模和点击路径建模；不定义独立图谱 schema，不提供独立 code-map 查询内核，不生成与 `wuyong-code-map` 或 `wuyong-business-map` 竞争的项目地图事实源。
- 页面、路由、组件、控件、业务行为、测试映射和点击路径若需要进入图谱，必须作为 `wuyong-code-map` 的节点/边/证据候选输入；候选状态、置信度、证据编号和查询规则以 `wuyong-code-map` 为准。
- `wuyong-code-map` 负责项目 `.code-map` 实例协议、graph review、freshness gate、diff overlay、static explorer、dashboard、guided tour 和 share pack。本模块不重复实现这些能力。
- 默认只读；修改文档或测试草案必须有用户明确授权。
- 敏感资料、secret 和未经授权的项目材料不得写未授权 GitHub、未授权 context 或未授权知识库。
- 联网业务背景默认由上游 `wuyong-business-map` 处理；本模块接收上游 Business Background Brief、source registry 或 source proposal。单独内部路由且需要联网时，必须确认业务域、关键词、允许或禁止来源和资料边界。
- 没有联网能力或用户不允许联网时，不伪造业务背景；输出待搜索关键词、推荐资料来源和待用户补充资料清单。
- raw evidence、截图、trace、DOM dump、日志和录屏只能进入 `ARTIFACT_ROOT`。
- `CONTEXT_ROOT` 只写 Markdown summary、handoff、manifest 和 artifact links。
- `KNOWLEDGE_ROOT` 默认只生成 knowledge-update-proposal，不直接写 verified knowledge。
- 不确定的控件含义、业务对象、状态流转或操作路径必须标记 `unverified`。
- 不要把 API smoke 冒充 UI 验收；UI 路径必须包含定位方式、用户动作、等待条件和可观察断言。
- 不 vendor 第三方测试或浏览器工具源码。

## 必填输入

- `PROJECT`
- `IMPLEMENTATION_ROOT`: 前端源码根目录
- `CONTEXT_ROOT`
- `ARTIFACT_ROOT`
- `KNOWLEDGE_ROOT`
- `FRONTEND_STACK`: React / Vue / Angular / Svelte / Next.js / Nuxt / Vite / Webpack / 其他 / 未知
- 业务背景：行业 / 产品类型 / 业务域、业务关键词、联网权限、指定可搜索网站、禁止搜索网站
- 输入材料：测试用例、操作手册、PRD / 业务说明 / 培训文档、接口文档 / OpenAPI / mock 数据、截图 / 录屏 / 历史 bug 报告
- 输出目标：code-map 前端候选输入、控件业务语义表、页面操作路径说明、测试用例到前端操作路径映射、Codex / Playwright / agent-browser 可用操作步骤、知识库 proposal
- 执行权限：只读分析、生成计划、允许生成测试草案、允许小范围修改文档或测试
- 验收标准：覆盖所有页面或指定页面、是否映射所有测试用例、是否产出自动化脚本草案、是否产出人工操作说明

信息不足时最多先问 5 个编号问题，不猜路径。

## 标准流程

1. Intake
   收集四类 root、allowed paths、no-touch paths、敏感资料/secret/raw evidence 风险、前端技术栈、业务背景、联网权限、输入材料、输出目标、执行权限、验收标准和停止条件。

2. Business Background Research
   用户允许联网时，基于业务域和关键词搜索公开资料并输出 Business Background Brief；不能联网时输出待搜索关键词、推荐资料来源和待用户补充资料清单。

3. Frontend Code Map / Adapter Extraction
   只读扫描前端源码、路由、页面、组件、表单控件、按钮、菜单、表格列、弹窗、搜索 / 筛选 / 排序 / 分页、状态管理、API 调用、权限判断、i18n、常量、测试文件和 mock 数据，生成可投影到 `wuyong-code-map` 的前端候选对象。

4. Code Map Projection Contract
   将页面、路由、组件、控件、用户动作、API / state、测试用例和点击路径整理成 `wuyong-code-map` 可消费的候选节点、候选边和证据摘要。不得把候选升级为已验证；不得绕过 `wuyong-code-map` 的 graph review / freshness / evidence 规则。

5. Control Semantics Mapping
   将源码证据、业务背景和材料映射到控件业务含义，输出 page / route、component、locator hint、visible label、business meaning、business object、user action、preconditions、expected result、related API / state、evidence、confidence。

6. Manual / Testcase Action Mapping
   读取测试用例、操作手册和业务说明，将自然语言步骤映射到 target page、target control、action、input、assertion、gap 和 confidence。

7. Click Path Model
   生成面向 Codex / Playwright / agent-browser / webapp-testing 的 scenario、actor、business goal、preconditions、navigation path、click/input/select steps、wait condition、assertion、evidence 和 status。动态页面必须写清 networkidle、visible selector、URL change、toast 或 table row updated 等等待条件。`click` 默认表示左键普通点击；右键、context menu、secondary click 或桌面热键步骤必须来自明确用户材料，并标记为 `manual_only` / `blocked_until_explicit_desktop_input_authorization`，不得生成可直接喂给 Playwright、browser 或 agent-browser 的执行动作；任何超出左键普通点击的输入都必须先经过 Policy Decision。

8. Evidence / Knowledge Routing
   使用 `wuyong-evidence-guardian`、`wuyong-knowledge-router` 和 `wuyong-knowledge-distiller` 的边界：raw evidence 进 `ARTIFACT_ROOT`，Markdown summary / manifest / links 进 `CONTEXT_ROOT`，稳定知识只生成 proposal。

9. Closeout Sync
   最终输出前进入 `wuyong-closeout-sync` checkpoint。真实写 README、AGENTS.md、docs、CONTEXT_ROOT 或 KNOWLEDGE_ROOT 前必须编号确认。

## 按需读取

- `references/business-background-research.md`：需要联网背景、行业资料或无联网降级策略时读取。
- `references/frontend-source-analysis.md`：需要识别路由、组件、状态、接口、权限、i18n、测试和 mock 时读取。
- `references/control-semantics.md`：需要生成控件业务语义表、置信度和证据链时读取。
- `references/click-path-model.md`：需要生成执行器点击路径、等待条件和断言时读取。
- `../../../wuyong-code-map/references/图谱模型.md`：需要把前端候选投影为 code-map 节点/边/证据字段时读取。
- `../../../wuyong-code-map/references/业务行为映射.md`：需要把控件、页面和用户动作接入业务行为链路时读取。
- `templates/*.md`：需要输出固定结构报告或表格时使用。

## 交付与验证

最终交付必须包含：

- Frontend Business Semantics Report
- Business Background Brief 或资料缺口
- Frontend Routes
- Code Map Frontend Projection Candidates
- Control Semantics Table
- Manual / Testcase Mapping
- Click Path Model
- Evidence Manifest
- Gaps and Unverified Assumptions
- Next Action
- Closeout Sync Report

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/scripts/macos/self-test.sh
python3 scripts/run_frontend_business_map_selftest.py
```

Windows 11 验证：

```powershell
powershell -ExecutionPolicy Bypass -File .\wuyong-task-wizard\internal-modules\wuyong-frontend-business-map\scripts\windows\self-test.ps1
py -3 scripts\run_frontend_business_map_selftest.py
```

Linux 验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/scripts/linux/self-test.sh
python3 scripts/run_frontend_business_map_selftest.py
```
