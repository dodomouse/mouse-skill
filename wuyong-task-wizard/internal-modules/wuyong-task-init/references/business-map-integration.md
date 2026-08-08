# Business Map Integration

本模块只编排 `wuyong-business-map` 的 source → claim → ontology/page → graph → gap 治理，
不定义第二套 source、claim、ontology、graph 或 manifest 格式。知识根由项目配置决定，
默认是 `docs/knowledge/`；CLI 可通过项目相对的 `--business-map-root` 覆盖，并可用
`--business-map-config` 指向既有配置。

来源类型只读取
`wuyong-business-map/references/source-registry-rules.md` 的 `source_type` 枚举；不得在
task-init 中维护另一份类别列表。实际治理仍由 `business_source_lint.py` 执行。

无来源结论、README 宣传、TODO、示例、stub、mock、fixture、类名或静态候选只能
`review_required|unverified`。内部来源不能进入 public output；第三方只保存 metadata、
短摘要和 claim map，不复制长内容。

既有知识库必须由 `wuyong-business-map/scripts/business_kb_validate.py` 只读验证。
validator `passed` 只证明结构合同成立；source、claim、node 必须非空，且存在
`review_required` gap 时集成仍为 `partial`，不得把 project init 提升为完整 `pass`。

明确 initialize/refresh 任务直接授权项目内知识根。缺失知识根时调用
`wuyong-business-map/scripts/business_kb_bootstrap.py`，在同一原子 transaction 内生成空
source registry、ontology、graph manifest、索引和配置；不虚构 source、claim、node 或 edge，
也不需要第二次确认。该空治理结构对“初始化知识库”这一产物目标是 `ready`，知识内容仍明确为
`proposal_only_until_evidence`，不宣称已经形成 verified knowledge。既有知识根不会被 bootstrap
覆盖，非官方且验证失败时保持 `blocked`。
