# Code And System Evidence Rules

- 代码模块、类、函数、字段、枚举只能作为静态证据。
- 代码线索不能直接等同于产品能力。
- 未运行测试不能写 `runtime_verified: true`。
- 未业务验收不能写 `business_verified: true`。
- 未真实环境验证不能写 `hardware_verified: true`。
- API 出现在代码中，不等于已对外发布。
- TODO / stub / mock / fixture 不得写成正式能力。
- 运行日志只说明该次运行观察到的事实，不自动推广为长期事实。
- 必须生成验证缺口。

转译规则：

- 代码证据 claim 的 `evidence_level` 默认是 `static_code_evidence`。
- 系统日志 claim 应记录运行范围、时间和环境，但 raw log 留在 artifact。
- 从代码或系统证据生成的业务知识默认 internal draft，除非后续 source / 验证允许公开。
