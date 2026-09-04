# 项目联合投影

这里提供可重建的代码—业务联合查询投影，不是第三套知识事实源。Code Map 保存代码节点与当前实现
证据；Business Map 保存业务事实以及正式代码关联；Architecture 保存当前/目标边界。联合投影只引用
两张图的 revision、摘要和已审查关系，删除后可重新生成。

`semantic_linker.py` 只产生 `review_required` 候选。代码 revision、Provider 版本、adapter 版本变化或
身份未解析时，`freshness.py` 将候选置为 `stale`/`review_required`；同名不会自动迁移。
