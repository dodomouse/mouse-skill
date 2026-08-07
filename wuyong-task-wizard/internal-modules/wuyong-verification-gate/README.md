# Verification Gate

该内部 Module 是验证规则的路由入口，只保留真实执行、Scope/Acceptance 映射和高风险独立 Review 的确定性合同。

实现事实源：

- 项目命令与 source/test 发现：`../../internal-runtime/test-evidence/`
- 命令执行与 oracle：`../../internal-runtime/foundation/assets/runtime/`
- Verification schema：`../../internal-runtime/verification/`
- 固定 Git Diff 与 Task/Scope Review：`scripts/`
- 独立 Review provenance schema：`templates/independent-review-provenance.schema.json`
- 独立 Review provenance validator：`scripts/independent_review_provenance.py`
- Code Map 影响面输入归一化：`scripts/code_map_review_context.py`

本目录不包含 reviewer 角色 prompt、普通 review checklist、CI 报告方法论或 Codex review facade。

所有 PASS 先要求同进程 Host Router 的 opaque route-admission capability，以及与其 route/policy/trigger/normalization/instruction 绑定精确匹配的 serialized projection；省略或不匹配均 fail closed。Serialized `true` 只能升级，`false` 不能降级。纯 JSON CLI 的低风险和高风险路径都只能 `unverified`。

高风险 policy trigger 为真时，`review_bundle.py` 和 canonical Verification runtime 还只接受宿主注入、且已注册到不可序列化 `HostReviewRegistry` 的 `HostReviewVerifier` 对象与非序列化 host receipt。Registry 由宿主按任务创建，预绑定 canonical Artifact root、repository identity、project slug 和 task/session identity；没有 JSON/CLI 注册形式，也不从 verifier 自报字段取得 canonical root。Verifier 认证 receipt 后读取真实 evidence JSON，拒绝缺失、越界、ancestor/descendant symlink 或 reparse、SHA-256 或内容不匹配，并签发 opaque context。Runtime 将验证通过的 context 转换为绑定当前 verification context 的内部 capability；缺 capability 时 canonical Gate 为 `unverified`，不得 PASS。生产模块不提供默认 verifier，旧 public factory永久禁用，caller 也不能直接向 bundle 传 context。Serialized provenance、serialized receipt、未注册 subclass、`independent` 或 `relationship` 均不拥有 authority。低风险独立 Review provenance 保持 `not_required`，但仍不能绕过 Host route admission。

该机制信任宿主进程注入的 adapter；Python 同解释器内任意恶意代码不属于硬安全边界，也不声称提供跨进程或外部系统的密码学 attestation。Bundled CLI 未接入 Host route admission 或 host verifier，因此所有路径 fail closed。

Serialized schema 校验入口是 `validate_serialized_independent_review_provenance`：合法输入返回 `schema_valid=true`、`status=schema_valid_untrusted`、`authority=none`、`pass_eligible=false`。兼容旧名的 validator 标记 `deprecated_untrusted`，也永远不能作为第二个 completion authority。
