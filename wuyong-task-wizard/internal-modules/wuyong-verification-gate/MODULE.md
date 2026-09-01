---
name: wuyong-verification-gate
description: 内部确定性验证门禁：执行真实项目验证，并把 Acceptance、Changed File、Scope 与高风险独立 Review 绑定到同一任务 Diff。
---

# Verification Gate

`verification_generated_paths` cannot auto-classify source-code suffixes. Generated source requires an explicit final Scope mapping with generator/artifact provenance; ordinary source remains unrelated until the model supplies a justified requested/support mapping.

Requirement provenance（当前真实 Host 任务指令是否把独立 Review 设为完成条件）与 reviewer identity provenance（reviewer/implementer 身份来源）是两层独立条件。当前调用方 `independent_review_mandatory` 布尔值与 Route requirement JSON 都不具用户意图权威，不能证明要求存在，也不能以 `false` 或省略证明要求不存在。仓库既没有绑定 instruction 摘要、requirement/policy、repository、task、Scope 且由 Verification 实际消费的 Host attestation，也没有可用的原生 Host 身份证明。公开的 `create_trusted_independent_review_receipt` 仅绑定 review 字段、Diff、Scope session 与结果摘要；调用者传入的 implementer/reviewer 字符串和同进程 resolver 都不能证明身份。因此 mandatory 链当前为 partial/unverified，该 receipt 只用于诊断。未来必须先具备并消费 requirement 绑定，再独立取得 Host 身份与 assignment 证明，才可能启用 mandatory valid path。建议性 review 仍可回退到 self review、targeted tests 与 residual-risk note。

`wuyong-verification-gate` 不是公开入口。Wizard 只在需要验证完成状态或高风险独立 Review 时按需调用。

## 唯一职责

- 项目原生命令发现由 `internal-runtime/test-evidence/test_evidence.py` 提供；本 Module 不维护第二套 CI 方法论。
- 命令执行、exit code、output、truncation 和 oracle 判定由 `internal-runtime/foundation/assets/runtime/verification_runtime.py` 及其 Gate core 提供。
- `scripts/review_bundle.py` 只接受当前任务的 `review_target.kind=local`，从 `git diff HEAD --` 生成 file fingerprint、hunk hash 和 task Diff 证据；branch/commit 字符串不能绕过当前 Scope 绑定。
- Bundle 用 pre-verification audit 中的 `scope_review_inputs` 调用 Scope owner 实时重算；serialized status/file rows 只作 mismatch 诊断，实时重算不可用或 repository/session/contract/task 绑定不符时不具备通过资格。`scripts/task_scope_review.py` 只消费这份实时结果。
- `scripts/independent_review_provenance.py` 校验 reviewer/implementer 身份、fresh-minimal context、固定 Diff、Scope session、task Diff 与 review evidence owner 的一致绑定。
- Global Review 与 Task/Scope Compliance 独立，按 `union_without_suppression` 合并；最终 completion authority 仍是 Verification Gate。

## 判定合同

- 项目标准 test、lint、typecheck、build、compile、validator 的 exit code 是合法 oracle；非零或 timeout 不得 `pass`。
- output 截断且 exit code 是 authoritative oracle 时可 `pass` 并记录 warning；输出型 oracle 依赖被截内容时保持 `unverified`。
- Acceptance/mapping 按风险和实际执行结果生成；无关修改、`no_touch` 或仓库外修改不得 `pass`。
- `waived_by_user` 不得改写成 `pass`。
- 高风险 Review 必须绑定固定真实 Diff；reviewer 输出本身不是完成证据。
- 高风险 Review 缺少宿主 reviewer 时降级为 self review、targeted tests 和 residual-risk note；只有经 Host-bound current task instruction/requirement attestation 证明的用户要求，才能成为 mandatory 完成条件。当前 caller bool/Route JSON 不具该权威。
- 调用方 JSON 中的 `independent`、`relationship` 或完整 serialized provenance 均不拥有 authority，不能使 Review 通过。
- `reviewed_at` 必须落在当前 UTC 的过去 24 小时至未来 5 分钟区间；签发与最终判定都会复核。
- 普通 Direct Execution 不因本 Module 创建 runtime、context、artifact 或 task id。

## Managed Workflow 结果收据

Verification Gate 拥有 Managed Workflow 验证结果收据的字段合同、摘要绑定和可重放校验。唯一字段事实源是 `../../internal-runtime/verification/verification-result-receipt.schema.json`；本说明不复制该合同。

只有已准入的 Managed Workflow 在保留命令证据时才能持久化结果收据。Managed Decision Graph 适配器调用 Verification Gate owner API 生成并校验公开结果投影，通过安全 I/O 写入当前 workflow 的固定收据目录，再借 Workflow Runtime 的修订号 CAS 把根内链接附加到既有 `artifact_links`。适配器和 Workflow Runtime 都不能修改或升级验收项状态与整体完成状态；普通 Direct Execution 不读取或写入结果收据。

## 高风险独立 Review

以下变更触发 fresh-minimal 独立 Review 建议：public API、protocol、persistence format、security、authentication、authorization、concurrency、resource lifecycle、state machine、data migration、broad cross-module refactor、release/merge readiness。用户明确要求的 Review 只有完成可信 requirement 绑定后才升级为 mandatory。

高风险触发由现有 policy/route 字段提供；Verification Gate 不重复分类风险，但普通字段不能证明用户 mandatory 意图。未来可信路径必须先把 instruction 摘要、requirement/policy、repository、task 与 Scope 绑定并由 Verification 消费；若宿主提供独立 Review，身份 provenance 还应独立证明：

- reviewer identity 与 implementer identity 必须由可信 Host adapter 提供且二者不同；同进程 opaque receipt 只证明 runtime 签发及字段/diff/session/result 绑定，不认证 identity ref，也不是 caller provenance 或 Host attestation；
- fresh-minimal context 的文件集合和摘要绑定当前固定 Git diff、task diff 与 Scope session，未加载完整历史，raw evidence 只按链接读取；
- review evidence 的 owner 是 reviewer，结果摘要绑定实际 Global Review 输出且状态为 `pass`；
- review evidence JSON 必须真实存在于 host 指定的 Artifact root 内，路径不得越界或经过 symlink/reparse point，文件 SHA-256、内容与 owner/diff/scope/result/status 必须一致。

`templates/independent-review-provenance.schema.json` 描述可选独立 Review artifact；validator 校验身份、固定 Diff、路径和 digest。该 artifact 是风险证据，不铸造第二个 completion authority。

独立 review 使用普通结构化 evidence（status、review_mode、最终 task diff、findings、risk note）。建议性 review 缺失时回退到 self review 与 targeted verification；只有真实 Host 任务指令中的要求完成可信 requirement 绑定后，才要求最终 Diff 上的 fresh independent evidence。当前该绑定不存在，mandatory 链保持 partial/unverified。

普通低风险任务不启动独立 reviewer，也不增加持久化层。`run-and-evaluate` 直接依据真实命令和 Scope Session 绑定模式的最终 workspace actual diff 判定；route projection 缺失不影响 PASS。

## 自检

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-verification-gate/scripts/selftest.py
```
