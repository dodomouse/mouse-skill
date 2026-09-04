# 项目知识联合查询

Code Map 是当前实现与代码证据的负责人，Business Map 是业务事实和正式代码—业务关系的负责人，
Architecture 保存当前/目标边界与依赖。Project Intelligence（项目联合查询组件）只生成可重建投影，
不建立第三套权威知识库。

候选链路为：Graphify 提取候选，CodeGraph 核对符号，Code Map 形成实现观察，semantic linker 生成
跨图候选，Business Map 做身份、来源、业务关系类型、冲突和证据检查，最后用现有 Unified Graph IR
生成联合投影。Provider 节点 ID、community、risk 或 confidence 都不能直接晋升为稳定身份或已验证
事实。代码 revision 变化会传播 stale，关系回到 `review_required`。
