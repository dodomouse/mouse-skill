# Verification Profiles

Verification profile 是完成声明前选择的验证形态。它不等于只跑测试；每个 profile 都必须说明上下文、方法、证据和失败处理。没有 profile 或等价说明时，completion_decision 不能是 `completed`。

## ui-flow-verification

- when_to_use: 前端页面、浏览器流程、表单、导航、权限态、可视化或交互行为。
- required_context: 目标 URL、viewport、用户角色、关键路径、测试账号授权状态、expected UI state、allowed browser/tool policy。
- exit_criteria: 页面可加载；关键控件可见且可交互；核心流程完成；错误态和 loading 态可解释；截图/console/network evidence 已索引。
- evidence_types: screenshot、DOM snapshot、console summary、network summary、Playwright trace、manual observation summary、artifact link。
- common_gotchas: 只看静态页面不走流程；未等待异步状态；控件被遮挡；移动端文本溢出；浏览器状态污染；把截图当功能断言。
- failure_handling: 记录失败步骤、环境、selector/console/network 信号；区分产品失败、测试夹具失败和自动化失败；completion_decision 写 `partial` 或 `blocked`。

## cli-tty-verification

- when_to_use: CLI、TUI、交互式 shell、脚本 wrapper、命令行输出或跨平台命令。
- required_context: 命令、cwd、环境变量、平台、输入约束、退出码预期、超时和是否允许交互。
- exit_criteria: 退出码符合预期；stdout/stderr 关键信号存在；错误输出保真；无隐藏交互等待；跨平台 wrapper 可解释。
- evidence_types: command、exit_code、stdout/stderr summary、artifact full-output link、timeout status、platform info。
- common_gotchas: 只看 stdout 不看 exit_code；交互命令卡住；shell quoting 平台不兼容；把 warning 当 pass；截断掉关键 traceback。
- failure_handling: 保留退出码、错误摘要和 full-output recovery link；必要时转 `wuyong-environment-doctor` 或 `wuyong-ci-adapter`。

## data-state-verification

- when_to_use: 数据迁移、配置变更、文件生成、缓存、数据库状态、schema、idempotency 或状态机。
- required_context: 初始状态、目标状态、数据范围、只读/写授权、回滚路径、敏感字段脱敏规则。
- exit_criteria: 目标状态可查询；不变式成立；重复执行结果可解释；未触碰 no-touch 数据；raw dump 不进 Markdown context。
- evidence_types: redacted query summary、file checksum/size、schema diff、state transition table、artifact manifest、rollback evidence。
- common_gotchas: 只验证文件存在；没有检查内容；污染真实数据；把 raw dump 写入 Markdown；未验证幂等。
- failure_handling: 立即停止写入；标记受影响范围；保存 raw evidence 到 artifact；要求 rollback 或人工确认。

## release-verification

- when_to_use: release branch、版本注册、安装包、prompt pack、capability registry、发布前检查。
- required_context: release branch、changed files、version source of truth、install scope、validation command list、publish gate status。
- exit_criteria: 版本、registry、capability、routing、trigger、quick/full checks 与发布范围匹配；Human Ownership Gate 可解释。
- evidence_types: version verify、capability validate、registry check、routing/trigger selftest、run_all_checks summary、change impact report。
- common_gotchas: 忘记更新 `VERSION` 或 `wuyong-skill-versions.md`；手改派生 registry；跳过 routing consistency；把 unverified 写成 PASS。
- failure_handling: 先修 source of truth；重新生成派生 registry；失败项保持 `blocked` 或 `partial`，不进入 publish。

## review-verification

- when_to_use: diff review、PR review、Change Impact Review、安全审查、回归风险评估。
- required_context: task spec、diff summary、changed files、allowed/no-touch、acceptance matrix、validation results、known risks。
- exit_criteria: findings 有 file/line/evidence；non-findings 明确；测试缺口列出；安全/兼容性/可维护性已检查；无问题时明确写未发现。
- evidence_types: diff summary、findings table、validation matrix、security trigger result、rollback/follow-up notes。
- common_gotchas: 泛泛表扬；把风格偏好当严重问题；没有 line reference；忽略测试缺口；没有说明 residual risk。
- failure_handling: 输出 `not_verified` 或 `partial`；要求补 diff、补测试或人工 review；不得声称 ready-to-publish。
