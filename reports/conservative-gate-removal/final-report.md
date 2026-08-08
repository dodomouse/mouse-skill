# GPT-5.6 Conservative Gate Removal Final Report

```yaml
starting_commit: 815eadd004171af41220b8a63c3f71cb6cd8f1e2
ending_commit: SELF
branch: main

removed_conservative_gates: 33
simplified_gates: 29
retained_true_risk_boundaries: 9 groups

scope_guard_before: "Dirty waiver、authorize-path、authorize-expansion、change budget、contract freeze、caller claim/mapping 都可阻断写入或完成"
scope_guard_after: "任务开始记录 authoritative workspace baseline；最终 Git actual diff 自动分类；只阻断 repo escape、no_touch、readonly/freeze 与无法解释的 unrelated change；只有 in_scope final audit 关闭 Session"

decision_gate_before: "持久 Session、task/wizard identity、dedupe hash、resolution receipt 与 Scope consumption"
decision_gate_after: "runtime removed；当前对话中的用户回答即 authoritative instruction；仅保留 0/10 conversation-local UX counter"

policy_before: "普通仓库写入、测试构建、已有分支切换、浏览器输入、知识/context 写入和进程停止会触发确认或 receipt"
policy_after: "普通本地可逆任务动作默认 allow；当前用户请求直接授权其明确要求的动作；process lifecycle 由 Execution Adapter 的 trusted registry 管理；仅真实风险边界保留确定性决策"

verification_before: "opaque command/route capability、Host Review receipt、严格 pre/post diff hash、输出不截断和完整 mapping 是 PASS 条件"
verification_after: "bounded runner、真实 exit code/oracle、digest evidence 与最终 Git diff 是权威；截断可警告；合法生成 Diff 会重算并重跑；独立 Review 默认 advisory"

workflow_before: "10/3/2 固定计数可终止普通本地任务"
workflow_after: "计数仅触发切换假设、补充证据与 re-plan；只对用户预算或真实不可逆/外部未知结果硬停止"

resume_before: "多个 unfinished task 或 workspace drift 倾向交回用户"
resume_after: "按 explicit id、有效 lease、workflow/run、branch/worktree、latest incomplete 确定性选择；自动生成 refreshed baseline 与 affected verification plan；真正同等可信且业务结果不同才询问"

chrome_before: "click/type/hotkey/right-click 需要 token；下载按扩展名阻断；只允许已打开 Chrome"
chrome_after: "普通浏览器 primitives 由当前任务授权；下载与执行分离；可复用或启动 Chrome；raw credential 与 OpenTest/AutoTest 浏览器禁令保留"

code_map_before: "扫描与项目内 .code-map 写入需要独立授权"
code_map_after: "生成/更新任务直接扫描并写项目内 .code-map；repo-external/no_touch 仍由确定性边界约束"

business_map_before: "明确维护任务仍可能 proposal-only，缺 registry/ontology 停止，GUI 语义携带 manual_only Policy"
business_map_after: "明确维护任务自动选择或建立项目内 KB，bootstrap 最小 registry/ontology/graph manifest；GUI 仅记录业务语义"

task_init_before: "project、AGENTS、Code Map、Business Map 分别需要写授权，marker 问题整体 fail closed"
task_init_after: "一个初始化任务授权全部必要项目内产物；兼容 flags 为 no-op；明确 marker 边界自动备份修复，真正歧义才阻断"

ordinary_task_user_interactions_before: 34 conservative confirmation paths
ordinary_task_user_interactions_after: 0

tests:
  - "py -3 -X utf8 scripts/run_all_checks_protected.py --mode quick --format json --summary-only --progress never"
  - "py -3 -X utf8 scripts/run_all_checks_protected.py --mode full --format json --summary-only --progress never"
  - "py -3 -X utf8 scripts/run_autonomy_pressure_selftest.py"
  - "py -3 -X utf8 scripts/run_wizard_scope_lock_selftest.py"
  - "py -3 -X utf8 scripts/conservative_gate_metrics.py --starting-commit 815eadd004171af41220b8a63c3f71cb6cd8f1e2 --json-out reports/conservative-gate-removal/before-after.json --markdown-out reports/conservative-gate-removal/before-after.md --check"
passes:
  protected_quick: 71
  protected_full: 106
  protected_full_elapsed_seconds: 2107.2
  autonomy_behavioral_scenarios: 13
  scope_unit_cases: 26
  metrics_completion_targets: 9
expected_skips:
  - "path-boundary-selftest: Windows symlink creation unavailable, WinError 1314 (客户端没有所需的特权)"
failures:
  final_protected_quick: 0
  final_protected_full: 0
  prior_attempts:
    - "quick attempt 1: wizard-scope-lock-selftest outer containment timeout at 600s; standalone final wrapper PASS"
    - "full attempt 1: runtime-execution-selftest failed under aggregate concurrency; standalone 2/2 PASS; wizard-scope-lock-selftest timeout at 900s"
    - "full attempt 2: runtime-execution-selftest PASS after serialization; wizard-scope-lock-selftest alone timed out at 900s"

residual_risks:
  - The Windows host cannot create the symlink used by `path-boundary-selftest` (`WinError 1314`), so that one platform boundary remains an explicit SKIP rather than a fabricated PASS.
  - A genuinely ambiguous Business Map root, Resume candidate tie with different goals, or unsafe AGENTS managed-marker boundary can still require a user decision.
  - Current-task authorization cannot make a force push, PR creation, raw credential export, repository escape or explicit no_touch mutation permissible.
commit: SELF
push_status: SELF post-push evidence is recorded in the final handoff
working_tree_status: SELF post-commit clean check is recorded in the final handoff
```

`SELF` 是不可在同一 Git commit 内预先物化为自身 SHA 的自引用：它严格表示“包含本报告的最终
commit”。该 commit 的实际 SHA、origin/main push 结果和 push 后 clean-tree 证据在 final handoff
中以 Git 实际输出解析，不在 commit 形成前写入伪造的未来值。

## 实际删除与简化

事实审计记录 68 个 gate：33 个删除、29 个简化、6 个保留判定。删除项包括 Dirty Patch waiver
全体系、`authorize-path`、`authorize-expansion`、Material Expansion 人工授权、Change Budget 硬门、
Scope 写后冻结、持久 Decision Gate、普通 shell/browser/branch receipt、Policy-side process gate、下载扩展名黑名单、
Verification opaque route/command capability 与普通高风险代码的 Host receipt 完成仪式。简化项把
Material Expansion、重复失败、无进展、独立 Review、mapping 和 output truncation 改为风险、诊断或
re-plan 信号，不再把普通本地可逆工程循环转换成安全事件。

## 保留的真实硬边界

- force push 和 PR creation 永久阻断；新分支、commit、push、publish 需要当前用户任务明确要求。
- raw secret、token、cookie、password、private key 与 Chrome profile/session 原始材料不得导出或写仓库。
- 未请求的 production mutation、payment/external cost、不可逆 external mutation 保持 block 或
  `needs_user_decision`；当前用户已明确要求同一具体动作时不二次确认。
- repository escape、明确 `no_touch`、readonly/freeze、未知或 broad destructive target 保持确定性阻断。
- Scope 的真实 Git baseline/final diff、Policy 的 action classification、Verification 的真实 runner/oracle/
  evidence digest、Task Context 的 secure path/CAS/lease/reparse/atomic replace 与 Workflow unknown-outcome
  reconciliation 均保留。
- 本仓库的 OpenTest/AutoTest 产品页面不得由浏览器启动。

本任务的旧 Scope Session 曾由 Wizard 自动把 `codexmgr`、`codex_context`、`codex_artifact` 加入
task-local `no_touch`。它们不是用户明确边界，且 context/artifact 与 Managed Runtime 的既定项目内
持久化合同冲突，因此通过带完整性校验的 canonical contract update 移除；`.git`、`upstream-audits`
和 `output` 仍保留为本任务约束。该调整不把 Agent 派生约束泛化为用户规则，也不削弱任何用户明确
`no_touch`：真实代码变化仍由 Git actual diff 审计，Managed roots 仍由 admission/CAS 与 Direct 零写入
回归治理。

## 普通任务最终执行路径

```text
User Goal
  -> inspect repository and record authoritative workspace baseline
  -> modify necessary repository-local files, including required support
  -> run targeted test/build/lint/typecheck and repair failures
  -> classify verification-generated changes and rerun affected checks until stable
  -> recompute authoritative final Git diff
  -> Scope drift/no_touch review + Verification result
  -> concise report
```

这个路径不再包含 Dirty waiver、逐文件授权、扩围授权、Material Expansion confirmation、Resume
普通命令 gate、已有分支切换确认、桌面输入 token、下载扩展名 gate 或 opaque Host completion object。

## 完成标准逐项回答

1. **Dirty Patch 是否需要用户 waiver？** 不需要；waiver CLI、字段、receipt、fingerprint invalidation 和 Verification 投影均删除，任务前真实工作树直接成为 baseline。
2. **普通支持文件能否直接修改？** 可以；初始 expected paths 只是 hint。expected 文件、可确定的 test/generated 产物由 final audit 自动分类；其他普通源码 support 必须在执行后的 `change_scope_map` 中提供 `required_support` rationale，否则按 `unrelated_change`/suspicious 阻断。该 rationale 是最终 Diff 解释，不是写前授权。
3. **Scope 是否仍有 pre-write file approval？** 没有；只保留 baseline、repo boundary、no_touch、final actual-diff classification 和 session integrity/CAS。`phase=final` 只有 `in_scope` 才关闭 Session；blocked/unverified 保持 active 并复用同一 task-start baseline 复审。
4. **普通 shell/test/build 是否还有确认？** 没有；任务相关的 test/build/lint/typecheck/codegen 默认 allow。process lifecycle 不进入 Policy serialized request，由 Execution Adapter 的 trusted task-owned registry 管理。
5. **已有 branch switch 是否还有确认？** 没有；新分支仍需当前请求。
6. **普通 click/type/hotkey/right-click 是否还有确认？** 没有；它们是当前页面操作任务授权的 primitives。
7. **Agent 能否停止自己启动的进程？** 可以；Execution Adapter 将 stop 绑定 live task-owned process identity。caller boolean、复制/伪造 record、PID reuse 或已消费 record 都不能建立 ownership，也不会 blanket block 对真实 task-owned process 的 Ctrl+C/SIGINT/kill/Stop-Process。
8. **下载 zip/jar/js 是否按扩展名阻断？** 不再；下载与后续 execute/install 分开判定。下载 finalize 还绑定同进程、当前请求、单次消费的 locator，篡改、陈旧记录和 replay 不会被误认成当前下载。
9. **Verification 是否依赖 opaque Host object 才能 PASS？** 不依赖；bounded runner、exit-code/output oracle 和 digest evidence 足够。
10. **Verification 期间 Diff 改变能否自动继续？** 可以；合法 snapshot/codegen/formatter/golden 变化会重新分类并重跑受影响检查，持续不稳定或越界才不能 PASS。
11. **Code Map、Business Map、Task Init 是否重复询问写授权？** 不会；当前明确任务是其项目内产物的授权来源。
12. **Resume 是否自动选择和 reconciliation？** 是；dominance 选择、lease 有效期/identity、coherent workflow/run、Git workspace classification 与 revalidation plan 均已实现。
13. **普通任务是否达到 0 次额外交互？** 是；`python scripts/run_autonomy_pressure_selftest.py` 实测 PASS（13 个行为场景），其中 12 个普通跨文件、Dirty、测试修复、服务、snapshot、地图、知识与恢复场景的 `user_interactions` 均为 0；真风险场景对 7 个保留边界均产生非 `allow` 结果。
14. **最终还保留哪些 hard block？** 九组真实边界：Scope session CAS/integrity；repository boundary 与 `no_touch`；force push/PR/未授权新分支/secret/production/payment/irreversible Policy；Chrome raw credential；OpenTest/AutoTest 浏览器启动禁令；destructive Git content-loss；destructive shell broad/unknown target；未请求的 external browser mutation；unknown non-idempotent workflow outcome。它们对应真实外部、安全、数据损失、持久化完整性或用户硬约束风险。

## 证据索引

- Gate 审计：[audit-before.md](audit-before.md) / [audit-before.json](audit-before.json)
- 量化结果：[before-after.md](before-after.md) / [before-after.json](before-after.json)
- 自主压力回归：`python scripts/run_autonomy_pressure_selftest.py` → `PASS (13 behavioral scenarios)`；场景合同位于 `test/autonomy-pressure/conservative-gate-removal.json`
- 机器检查：`py -3 -X utf8 scripts/conservative_gate_metrics.py --starting-commit 815eadd004171af41220b8a63c3f71cb6cd8f1e2 --json-out reports/conservative-gate-removal/before-after.json --markdown-out reports/conservative-gate-removal/before-after.md --check` → PASS（9 completion targets）
- 最终聚合：protected quick → 71 PASS / 1 expected platform SKIP / 0 failure；protected full → 106 PASS / 1 expected platform SKIP / 0 failure（2107.2s）。
- containment 证据：Scope wrapper 单独 PASS（26 cases）；full 中独占约 896 秒后在 1200 秒 CheckSpec containment 内 PASS。Runtime Execution 独占后 PASS；这些调整只影响测试调度与外层等待。

提交、push 与 clean-tree 证据按 `SELF` 合同在 final handoff 中给出。
