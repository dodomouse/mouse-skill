# Frontend Business Map

## Purpose

执行 `wuyong-task-wizard` 内部「分析代码 -> 分析前端代码」路线，把前端源码、业务背景、测试用例、操作手册、接口文档或业务说明转换为 `wuyong-code-map` 可消费的页面/控件/交互候选、控件业务语义表、手册 / 测试用例映射和 Codex / Playwright / agent-browser 可用点击路径模型。

## Use When

- 用户需要理解前端页面控件的业务含义、业务对象、功能和操作路径，并把这些内容作为 code-map 前端候选输入。
- 用户提供测试用例、操作手册、PRD、业务说明、接口文档、OpenAPI 或 mock 数据，需要映射到前端控件。
- 用户需要生成页面操作路径说明或自动化执行器可用步骤。
- 用户允许结合联网业务背景，或需要在无联网时列出资料缺口。

## Variables

- `PROJECT`
- `IMPLEMENTATION_ROOT`
- `CONTEXT_ROOT`
- `ARTIFACT_ROOT`
- `KNOWLEDGE_ROOT`
- `FRONTEND_STACK`
- `BUSINESS_DOMAIN`
- `BUSINESS_KEYWORDS`
- `ONLINE_RESEARCH_ALLOWED`
- `TESTCASE_PATHS`
- `MANUAL_PATHS`
- `OUTPUT_GOAL`
- `ALLOWED_PATHS`
- `NO_TOUCH_PATHS`
- `ACCEPTANCE`

## Prompt

你正在执行 `wuyong-task-wizard` 内部前端 adapter module：`wuyong-frontend-business-map`。它是 `wuyong-code-map` 的前端适配层 / 专项 modeler，不是独立代码地图底座。不要要求用户记住或选择内部模块名称。公开任务入口仍然是 `$wuyong-task-wizard`；根级 `wuyong-business-map` 需要前端页面/控件业务语义时也可以调度本模块。

项目：

```text
{{PROJECT}}
```

路径：

```text
IMPLEMENTATION_ROOT={{IMPLEMENTATION_ROOT}}
CONTEXT_ROOT={{CONTEXT_ROOT}}
ARTIFACT_ROOT={{ARTIFACT_ROOT}}
KNOWLEDGE_ROOT={{KNOWLEDGE_ROOT}}
```

前端技术栈：

```text
{{FRONTEND_STACK}}
```

业务域：

```text
{{BUSINESS_DOMAIN}}
```

业务关键词：

```text
{{BUSINESS_KEYWORDS}}
```

联网研究权限：

```text
{{ONLINE_RESEARCH_ALLOWED}}
```

测试用例路径：

```text
{{TESTCASE_PATHS}}
```

操作手册路径：

```text
{{MANUAL_PATHS}}
```

输出目标：

```text
{{OUTPUT_GOAL}}
```

允许路径：

```text
{{ALLOWED_PATHS}}
```

禁止路径：

```text
{{NO_TOUCH_PATHS}}
```

验收标准：

```text
{{ACCEPTANCE}}
```

执行要求：

1. Intake：确认四类 root、允许路径、禁止路径、前端技术栈、业务域、关键词、联网权限、输入材料、输出目标和验收标准；信息不足时最多先问 5 个编号问题。
2. Business Background Research：允许联网时输出 Business Background Brief；无联网能力或不允许联网时输出待搜索关键词、推荐资料来源和待用户补充资料清单，不伪造业务背景。
3. Frontend Adapter Extraction：只读扫描页面/路由、组件、表单控件、按钮、菜单、表格列、弹窗、搜索 / 筛选 / 排序 / 分页、状态管理、API / 数据流、权限判断、i18n、常量、测试文件和 mock 数据。
4. Code Map Projection Candidates：输出可交给 `wuyong-code-map` 消费的页面/控件/交互候选、候选边、证据摘要和置信度；不得把候选升级为已验证，不得绕过 code-map 的 graph review / freshness / evidence 规则。
5. Control Semantics Mapping：输出 Control Semantics Table，字段包含 Page / Route、Component、Control Label、Control Type、Locator Hint、Business Meaning、Business Object、User Action、Preconditions、Expected Result、Related API / State、Source Evidence、Confidence。
6. Manual / Testcase Mapping：将测试用例或操作手册步骤映射到 Target Page、Target Control、Action、Input、Assertion、Gap、Confidence。
7. Click Path Model：生成 Scenario、Actor、Business Goal、Preconditions、Step No.、User Instruction、Locator Hint、Input Data、Wait Condition、Expected Result、Evidence、Status；等待条件必须写清 networkidle、visible selector、URL change、toast、table row updated 等。`click` 默认表示左键普通点击；右键、context menu、secondary click 或桌面热键步骤必须来自明确用户材料，并标记为 `manual_only` / `blocked_until_explicit_desktop_input_authorization`，不得输出可直接执行的 Playwright、browser 或 agent-browser 动作。
8. Evidence / Knowledge Routing：raw evidence、截图、trace、日志、DOM dump 只能进入 ARTIFACT_ROOT；CONTEXT_ROOT 只写 Markdown summary / manifest / artifact links；KNOWLEDGE_ROOT 默认只生成 proposal。
9. Confidence 必须区分 verified / likely / unverified；不要把 API smoke 冒充 UI 验收。

输出必须包含：

- Frontend Business Semantics Report
- Business Background Brief 或资料缺口
- Frontend Routes
- Code Map Projection Candidates
- Control Semantics Table
- Manual / Testcase Mapping
- Click Path Model
- Evidence Manifest
- Gaps and Unverified Assumptions
- Next Action
