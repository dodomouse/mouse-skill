# Verification routing

只在高风险 review、验证生成新 Diff、非标准 oracle 或用户要求独立 reviewer 时加载。字段级合同由 `../internal-modules/wuyong-verification-gate/` 维护。

- 验证产生合法 snapshot、codegen、lock、formatter 或 golden 变化时，重新分类 Diff 并重跑受影响检查。
- 高风险 review 在宿主可用时使用 fixed real diff 的 fresh reviewer；宿主不可用时采用 self-review、targeted tests 与 residual-risk 说明。
- 用户是否明确要求独立 reviewer 的 requirement provenance，与 reviewer/implementer identity provenance 是两层独立条件。
- Caller `independent_review_mandatory` 布尔值与 Route requirement JSON 只作路由或诊断，不能证明当前真实 Host 任务指令提出或未提出 mandatory 要求。
- 当前缺少绑定 instruction 摘要、requirement/policy、repository、task、Scope 且由 Verification 实际消费的 Host attestation，也缺少原生 reviewer 身份凭据；mandatory 链保持 partial/unverified。
- 未来只有上述 requirement 绑定被 Verification 消费后，系统才能把该要求作为 mandatory 条件；其 fresh independent evidence 还必须另有可信身份与 assignment 证明。
- 对未形成可信 mandatory requirement 的建议性路径，不因 Diff hash 更新或缺少 opaque Host object 否决由真实命令、oracle 和 Scope audit 支持的 PASS。
