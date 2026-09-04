# 外部 Provider 候选接入

Graphify、CodeGraph 与 code-review-graph 只能提交绑定成功运行回执和必要定位材料的 Candidate Bundle
（候选结果包）。`provider_candidate_adapter.py` 会拒绝截断、失败、身份不匹配和缺少定位材料的运行，
并生成新的 Code Map 候选身份；上游节点 ID 不会直接成为 Wuyong 稳定 ID。

Graphify 是优先的多来源候选提取能力之一，不替代 Code Map。`EXTRACTED` 仍为 candidate；`INFERRED`
最高为 possible/review_required；`AMBIGUOUS` 保持身份未解析。community、risk score、test gap 都只是
排序或检查候选。Provider 不可用时，内建确定性扫描继续工作，同时如实报告缺失能力。

候选需再经过现有 `external_graph_provider_intake.py` 的 revision、覆盖范围和 Unified Graph IR（统一图
结构）检查，才能由 Code Map 决定是否采用。
