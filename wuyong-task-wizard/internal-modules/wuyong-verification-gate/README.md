# Verification Gate

Requirement provenance（当前真实 Host 任务指令是否要求 mandatory review）与 reviewer identity provenance（reviewer/implementer 身份来源）是两层独立条件。Caller bool 与 Route JSON 均不具用户意图权威，不能证明要求存在或不存在。当前既缺少绑定 instruction 摘要、requirement/policy、repository、task、Scope 且由 Verification 实际消费的 Host attestation，也没有可复用的原生 Host 身份或 assignment 证明。公开 same-process receipt factory 与调用者提供的 resolver 只能校验字段绑定，不能补足任一来源证明；其结果固定为诊断用途，mandatory 链保持 partial/unverified。建议性 review 不受此限制，仍按 self review、targeted tests 和 residual-risk note 回退。

Task Scope review uses the Scope owner’s live recomputation as its only classification authority. Serialized audit rows provide replay inputs and mismatch diagnostics, not authorization; missing replay input, live audit failure, or repository/session/contract/task mismatch is not pass-eligible. Review bundles accept only the current local `HEAD`-to-working-tree target. Missing or invalid canonical rows remain `unrelated_change`.

该内部 Module 是验证规则的路由入口，只保留真实执行、Scope/Acceptance 映射和高风险独立 Review 的确定性合同。

实现事实源：

- 项目命令与 source/test 发现：`../../internal-runtime/test-evidence/`
- 命令执行与 oracle：`../../internal-runtime/foundation/assets/runtime/`
- Verification schema：`../../internal-runtime/verification/`
- Managed Workflow 结果收据 schema：`../../internal-runtime/verification/verification-result-receipt.schema.json`
- 固定 Git Diff 与 Task/Scope Review：`scripts/`
- 独立 Review provenance schema：`templates/independent-review-provenance.schema.json`
- 独立 Review provenance validator：`scripts/independent_review_provenance.py`
- Code Map 影响面输入归一化：`scripts/code_map_review_context.py`

本目录不包含 reviewer 角色 prompt、普通 review checklist、CI 报告方法论或 Codex review facade。

所有 PASS 基于 runtime 实际运行的 argv、退出码、digest-bound evidence、Scope Session 绑定模式的最终 workspace actual diff 和风险相关 Acceptance 证据。CLI、Codex 与 Host adapter 共用相同的结构化判定；但当前结构化判定不会把 caller mandatory bool 或 Route JSON 当作 Host-bound 用户指令证明。

高风险 policy trigger 是 review 建议信号。宿主支持真实 subagent 时使用 fresh reviewer；不支持时使用实施者 self review、targeted tests 和 residual-risk note。只有当前真实 Host 任务指令中的要求完成可信 requirement 绑定后，缺少最终 Diff 上的结构化 fresh-review evidence 才能成为硬完成条件；当前链仍为 partial/unverified。

独立结果的 `reviewed_at` 只接受过去 24 小时至未来 5 分钟。Runtime-issued opaque receipt 不认证身份引用；未来可信 Host 必须分别提供 current task instruction/requirement 绑定和不同的 implementer/reviewer identity，把 requirement/policy、repository、task、Scope 与 resolver 生命周期限制在当前任务，并由 Verification 实际消费这些绑定。

Verification 仍保留 evidence 路径边界、SHA-256、symlink/reparse 检查、命令 argv/timeout 和 secret redaction；这些是确定性证据保护，不是用户确认。

Managed Workflow 需要跨会话恢复验证关系时，Managed Decision Graph 适配器调用 Verification Gate owner API 生成并校验可重放的不可变结果收据，再通过安全 I/O 将其写入当前 workflow 的固定目录。该收据由 Verification Gate 拥有并按独立 schema 校验，只保存 owner 定义的公开结果投影；适配器借 Workflow Runtime 的修订号 CAS 附加根内 `artifact_links`，并在后续显式同步时安全发现、重放和引用收据，不复制或升级验收项状态或整体完成状态。普通 Direct Execution 不生成该收据。

`independent-review-provenance.schema.json` 只约束普通结构化 review evidence；不存在第二个 completion authority。
