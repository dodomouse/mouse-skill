# 代码与业务关联采纳

Business Map 是业务事实和正式代码—业务关系的唯一采纳负责人。Graphify、CodeGraph、Code Map 和
`semantic_linker.py` 只能形成 `candidate`/`review_required` 输入，不能证明业务原本就应如此。

采纳前检查业务与代码身份、待核实陈述、业务关系类型、冲突、可复核依据和代码 revision。结果仅为
`ADMIT`、`SUPERSEDE`、`CONFLICT`、`REVIEW_REQUIRED` 或 `REJECT`。
候选中的自报布尔值不能通过检查；检查结果由调用 Business Map admission 的独立参数传入，正式返回
会把关系状态规范化为 `admitted`。检查参数必须携带规范化候选内容摘要，关系类型、两端身份、依据或
revision 任一变化后，旧检查结果都不能复用。
重命名、移动、删除或 revision 变化会使关系 stale，并重新解析身份；同名不会自动迁移。Code Map 只
保存反向查询投影，不复制业务事实，联合视图可随时从两张图重建。
