# wuyong-frontend-business-map

## 定位

`wuyong-frontend-business-map` 是内部前端业务地图调度工具，也是 `wuyong-code-map` 的前端适配层 / 专项 modeler，用于结合前端源码、业务背景、测试用例、操作手册、接口文档或业务说明，输出 `wuyong-business-map` / code-map 可消费的页面/控件/交互候选、控件业务语义表、手册 / 测试用例映射和点击路径模型。

统一图谱 schema、节点/边、证据、置信度、查询、dashboard、guided tour 和 share pack 由 `wuyong-code-map` 负责。本模块不作为根级公开 skill 或独立代码地图底座。

公开入口仍然是：

```text
使用 $wuyong-task-wizard
```

用户选择 `3. 分析代码` -> `1. 分析前端代码` 后，由 wizard 内部路由到本模块；根级 `wuyong-business-map` 在需要前端页面/控件业务语义时也可以内部调度本模块。

## 输入

- 前端源码根目录
- 资料边界、allowed paths 和 no-touch paths
- CONTEXT_ROOT / ARTIFACT_ROOT / KNOWLEDGE_ROOT
- 前端技术栈
- 业务域、关键词和联网权限；联网业务背景默认由上游 `wuyong-business-map` 处理
- 测试用例、操作手册、PRD、接口文档、mock 数据、截图、录屏或历史 bug 报告
- 输出目标、执行权限和验收标准

## 输出

- Frontend Business Semantics Report
- Code Map Frontend Projection Candidates
- Control Semantics Table
- Manual / Testcase Mapping
- Click Path Model
- Evidence Manifest
- Gaps and Unverified Assumptions
- Closeout Sync Report

## 安装

本模块随 `wuyong-task-wizard` 源码维护，不作为根级公开 skill 单独安装。

## 自检

```bash
python3 scripts/run_frontend_business_map_selftest.py
bash wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/scripts/self-test.sh
```
