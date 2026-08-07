---
name: wuyong-verification-gate
description: 内部确定性验证门禁：执行真实项目验证，并把 Acceptance、Changed File、Scope 与高风险独立 Review 绑定到同一任务 Diff。
---

# Verification Gate

`wuyong-verification-gate` 不是公开入口。Wizard 只在需要验证完成状态或高风险独立 Review 时按需调用。

## 唯一职责

- 项目原生命令发现由 `internal-runtime/test-evidence/test_evidence.py` 提供；本 Module 不维护第二套 CI 方法论。
- 命令执行、exit code、output、truncation 和 oracle 判定由 `internal-runtime/foundation/assets/runtime/verification_runtime.py` 及其 Gate core 提供。
- `scripts/review_bundle.py` 从固定真实 Git target 生成 file fingerprint、hunk hash 和 task Diff 证据。
- `scripts/task_scope_review.py` 确定性检查 Acceptance、Changed File、Scope audit 和同文件 semantic hunk mapping。
- `scripts/independent_review_provenance.py` 校验 reviewer/implementer 身份、fresh-minimal context、固定 Diff、Scope session、task Diff 与 review evidence owner 的一致绑定。
- Global Review 与 Task/Scope Compliance 独立，按 `union_without_suppression` 合并；最终 completion authority 仍是 Verification Gate。

## Fail-closed 合同

- exit code 为 0 但没有可接受 oracle 时不得 `pass`。
- output 被截断时不得 `pass`。
- Acceptance、Changed File、source/test 或 Scope 映射缺失时不得 `pass`。
- `waived_by_user` 不得改写成 `pass`。
- 高风险 Review 必须绑定固定真实 Diff；reviewer 输出本身不是完成证据。
- 高风险 Review 缺少宿主注入的 `HostReviewVerifier` 和非序列化 host receipt，或 reviewer 与 implementer 身份相同，结果必须为 `inconclusive` 且不得完成。
- 调用方 JSON 中的 `independent`、`relationship` 或完整 serialized provenance 均不拥有 authority，不能使 Review 通过。
- 普通 Direct Execution 不因本 Module 创建 runtime、context、artifact 或 task id。

## 高风险独立 Review

以下变更需要 fresh-minimal 独立 Review：public API、protocol、persistence format、security、authentication、authorization、concurrency、resource lifecycle、state machine、data migration、broad cross-module refactor、release/merge readiness，以及用户明确要求的 Review。

高风险触发由现有 policy/route 字段提供；Verification Gate 不重复分类风险。通过所需 provenance 必须同时证明：

- reviewer identity 与 implementer identity 均来自 host adapter 或 Verification Gate runtime，且二者不同；
- fresh-minimal context 的文件集合和摘要绑定当前固定 Git diff、task diff 与 Scope session，未加载完整历史，raw evidence 只按链接读取；
- review evidence 的 owner 是 reviewer，结果摘要绑定实际 Global Review 输出且状态为 `pass`；
- review evidence JSON 必须真实存在于 host 指定的 Artifact root 内，路径不得越界或经过 symlink/reparse point，文件 SHA-256、内容与 owner/diff/scope/result/status 必须一致。

`templates/independent-review-provenance.schema.json` 只描述可序列化输入，不授予权限。生产模块没有可以用任意 caller 数据铸造 authority 的默认 factory；旧 public factory 永久禁用。宿主 adapter 必须实现抽象 `HostReviewVerifier`，并创建不可序列化的 `HostReviewRegistry`，将 verifier 对象预绑定 canonical Artifact root、repository root/identity、project slug、task/session identity。Registry 只能作为同进程 host 参数传递，没有 JSON/CLI 注册形式。Verifier 认证非序列化 receipt 后才能签发 opaque context，canonical Verification runtime 再把通过的 provenance 铸造成绑定当前 verification context 的内部 capability；`review_bundle.py` 不接受 caller 直接传 context，也不信任未注册 subclass 或 verifier 自报 root。这是 trusted host process boundary，不是 Python 同进程内恶意代码的硬隔离，也不是外部密码学 attestation；bundled CLI 没有 registry 注入面，不能使高风险 Review PASS。

`validate_serialized_independent_review_provenance` 只返回 `schema_valid`，结构合法时状态为 `schema_valid_untrusted`、`authority=none` 且 `pass_eligible=false`。旧 `validate_independent_review_provenance` 仅为 deprecated untrusted wrapper，同样永不授予 completion eligibility。

普通低风险独立 Review 未提供 provenance 时返回 `not_required`，不启动独立 reviewer，也不增加持久化层；但所有 PASS 仍必须具备同进程 Host route-admission capability 与精确匹配的 serialized projection。投影省略或 route/policy/trigger/normalization/instruction 绑定不一致均为 `unverified`，JSON `true` 只能升级、`false` 不能降级。Bundled JSON CLI 无 Host 注入面，低风险和高风险都不得 PASS。

## 自检

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-verification-gate/scripts/selftest.py
```
