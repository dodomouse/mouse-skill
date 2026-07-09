# Task Classification

## Size

tiny:
  单文件、简单说明、无路径依赖、无执行风险。

small:
  局部文档、只读扫描、小范围 prompt 渲染、轻量证据审查。
  分析代码场景中，单页面或少量页面的前端代码分析、只做代码地图、局部接口或测试覆盖分析归为 small。

medium:
  需要多文件分析、源码理解、用例归一化、接口设计或少量实现。
  分析代码场景中，多页面、多角色、多业务流程、多测试用例、接口 / 数据流映射或测试用例到控件操作映射归为 medium。

large/playdown:
  跨阶段、跨模块、需要状态机、Worker、recovery、证据和长时间执行。
  分析代码场景中，大型系统、多模块、多轮业务背景搜索、多执行器验证或需要长期证据管理时归为 large/playdown，默认先 plan-only。

takeover:
  项目已有未知 Codex 运行痕迹、未提交改动、artifact、日志或测试输出，但没有 handoff / summary / context 记录。
  默认只读，不继续执行。
  必须先输出 Takeover Report。

new-project/agent-friendly:
  从零启动新项目，目标是生成 agent-friendly 计划或项目骨架。
  默认 plan-only；目标目录、写入授权、文件清单、allowed/no-touch 和 validation commands 未确认时不得 scaffold。
  scaffold 只允许写空目录或安全目录，不覆盖已有文件，不初始化 git，不 commit，不 push，不创建 PR。

## Routing

tiny/small:
  内部使用 `wuyong-habit-lite`

medium:
  内部使用 `wuyong-habit-lite` + 相关支撑 skill
  必要时升级到 `wuyong-habit-full`
  分析前端代码默认以 `wuyong-code-map` 为统一图谱底座，并使用 `wuyong-frontend-business-map` 作为前端 adapter

large/playdown:
  内部使用 `wuyong-habit-lite` + `wuyong-task-playdown` plan-only
  用户确认后再 `wuyong-habit-full` + `wuyong-task-playdown`

takeover:
  内部使用 takeover protocol + code-map + operation-guardrails + evidence-guardian + knowledge-router
  如果重建出的任务属于 large/playdown，必须先进入 `wuyong-task-playdown` plan-only

new-project/agent-friendly:
  plan 路由使用 `wuyong-hmex-intake` + `wuyong-interface-designer` + `wuyong-vertical-slice-planner`
  scaffold 路由额外使用 `wuyong-operation-guardrails` + `wuyong-policy-enforcer`
  route id: `new-project.agent-friendly`

## Safety Defaults

- 信息不足时默认先归为 blocked-for-input，而不是进入执行。
- 出现敏感资料、secret 或未授权写入风险时，必须先确认 allowed paths 和 no-touch paths。
- large/playdown 先 plan-only；不直接进入 Worker 执行。
- takeover 默认只读；先冻结现场、重建上下文、输出 Takeover Report，再由用户选择下一步。
- new-project/agent-friendly 默认 plan-only；scaffold-authorized 必须确认目录、写入、文件清单、allowed/no-touch 和 validation commands，且不得覆盖已有文件。
- 面向用户时只显示中文编号选项，不要求用户选择内部 skill 名称。
