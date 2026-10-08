# code-review-graph 采用关系

code-review-graph 已从“只借鉴设计概念”扩展为固定外部能力提供方（Provider，即由内部适配器受控调用的候选分析工具）。完整身份、安装边界和更新流程见 [Provider 说明](providers/code-review-graph.md)。

固定版本仍为 `2.3.9`，固定提交仍为 `343ab7cea29d47a3e805381e09f8243a43d43d88`。仓库只保存由该发布版核心依赖生成的冻结 `uv.lock` 与最小项目清单，不复制解析器、私有 SQLite 格式、界面、Skill、MCP（模型上下文协议）配置、Hook 或 daemon 源码。核心依赖虽然包含 MCP 与文件观察库，统一安装和运行链路也不会据此创建 MCP 配置、启动常驻服务或安装 Hook。

原有四项本地设计仍有效：内容摘要无变化时跳过、反向依赖的有界重新解析、边删除回执，以及严格的外部候选接收。新增运行接入不会改变这些边界：

- Provider 生成差异影响、受影响流程、测试缺口和最小审查上下文候选；
- `wuyong-code-review` 负责 Review Run 和 Finding 合同；
- `wuyong-code-map` 负责当前实现事实和确定性影响查询；
- 最终验证仍只接受真实命令、测试和运行结果。

普通任务不自动安装、启动服务或检查更新。标准安装通过统一 Provider Manager 完成隔离安装、身份核对和握手，任一必需 Provider 失败时不开始更新公开 Skills。
