# Knowledge Lifecycle Operations

在用户明确 BUILD/MAINTAIN/PROMOTE/PROJECT，或 facade 需要协调这些 operation 时读取；普通查询不加载。

- BUILD：resolve/bootstrap → model-produced Candidate Pack → admission → graph/pages/index → PROJECT → validate。
- MAINTAIN：比较 source digest/state，只传播受影响 claim/entity/relation/page/CONTEXT 的 freshness。
- PROMOTE：持久化 Candidate Pack 与 decision artifact；只有 safe closure 写 canonical fact。
- PROJECT：只从 canonical artifacts 生成，输出保存 source digest，check 必须识别 stale/manual drift。

`scripts/business_map.py` 是轻量 facade，不理解自然语言材料，也不建立 runtime/scheduler。
