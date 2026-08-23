# references 目录

本目录保存 `wuyong-code-map` 的通用方法说明。

这些文档只定义代码地图的结构、图谱模型、扫描阶段、证据规则、业务行为映射、架构评审、代码评审集成协议、项目 `.code-map` 实例协议和最小静态图谱构建规则。

本目录不保存任何具体项目的真实代码地图、业务知识、运行证据或 raw evidence。

V0.4 的项目实例协议只用于授权模型、只读扫描计划和候选映射说明；候选默认未验证，不代表真实项目事实。

V0.5 的最小静态图谱构建只消费 scan-plan JSON，把候选转换为 code-map JSON / JSONL / SQLite；所有生成节点和边默认未验证，synthetic 业务行为只适用于 synthetic fixture。

V0.6 的完整代码理解底座只在授权边界内生成扫描结果和结构候选，并提供图谱审查、新鲜度 / 增量 / diff overlay、静态导出、导览和分享包；所有候选默认未验证，stale graph 不能用于阻断级 review。

新增静态探索与分享包资料：

- `外部图谱工具no-vendor摄取.md`：记录 Understand Anything 的来源、摘要、claim map、采纳 / 拒绝决策和本地改写建议，不复制外部源码。
- `外部图谱Provider候选摄取.md`：定义固定 artifact/revision、候选摘要绑定和低置信度 Graph IR changeset 边界。
- `静态探索导出与分享包.md`：定义 `explorer-data.json`、单文件 dashboard、确定性 guided tour 和 share pack 的本地输出协议。
- `有界查询与上下文切片.md`：定义共享 Graph IR 的 node / edge / evidence / token 预算、shown / total、稳定截断原因、Honest Zero 和精确 context bundle 合同。
