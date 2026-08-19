# Verification Gate

Task Scope review consumes canonical Scope audit fields `actual_changed_files`, `no_touch_files` and `change_scope_map` as its only classification authority. It never reconstructs the Git file list from semantic evidence and never classifies an unmapped source, test or generated-looking path on its own. Missing or invalid canonical rows remain `unrelated_change`. Legacy `no_touch_violations` / `file_results` fields are migration diagnostics only and cannot grant or suppress compliance.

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

所有 PASS 基于 runtime 实际运行的 argv、退出码、digest-bound evidence、最终 Git Diff 和风险相关 Acceptance 证据。CLI、Codex 与 Host adapter 共用相同的结构化判定。

高风险 policy trigger 是 review 建议信号。宿主支持真实 subagent 时使用 fresh reviewer；不支持时使用实施者 self review、targeted tests 和 residual-risk note。只有当前用户明确要求独立 reviewer 验收时，缺少最终 Diff 上的结构化 fresh-review evidence 才是硬完成条件。

Verification 仍保留 evidence 路径边界、SHA-256、symlink/reparse 检查、命令 argv/timeout 和 secret redaction；这些是确定性证据保护，不是用户确认。

Managed Workflow 需要跨会话恢复验证关系时，Managed Decision Graph 适配器调用 Verification Gate owner API 生成并校验可重放的不可变结果收据，再通过安全 I/O 将其写入当前 workflow 的固定目录。该收据由 Verification Gate 拥有并按独立 schema 校验，只保存 owner 定义的公开结果投影；适配器借 Workflow Runtime 的修订号 CAS 附加根内 `artifact_links`，并在后续显式同步时安全发现、重放和引用收据，不复制或升级验收项状态或整体完成状态。普通 Direct Execution 不生成该收据。

`independent-review-provenance.schema.json` 只约束普通结构化 review evidence；不存在第二个 completion authority。
