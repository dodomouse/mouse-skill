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

未获业务知识写授权时，manifest 只保存请求 proposal，不创建知识根。新知识根获授权时
直接读取官方 `target-kb-config-template.yml`，只定制 `target_kb.root` 与已授权的目标
配置路径，再生成最小 README 和 verification-gap 页面；不得复制维护模板字段。后续治理
文件完全由 `wuyong-business-map` 负责。既有知识根不会被 bootstrap 覆盖，验证失败时
保持 `blocked`。
