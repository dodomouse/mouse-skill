---
name: wuyong-task-wizard
description: 吴勇工程任务的唯一公开入口；为强 Agent 模型提供指令分析、风险授权、按需运行时准入、确定性验证和结果报告，不规定模型如何思考或实施。
---

# Wuyong Task Wizard

面向 GPT-5.6 Sol、Claude Opus、Gemini 及更强自主工程模型；用户直接描述目标，不选择内部 route/Module。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
default_execution: direct
managed_runtime_only_when_needed: true
default_user_interactions: 0
max_user_interactions_per_task: 10
scope_lock_required_for_writes: true
high_risk_policy_gate: true
completion_authority: verification_gate
publish_requires_explicit_authorization: true
explicit_commit_push_execution: direct_native_git
wizard_session_persistence: best_effort
wizard_session_retention: 3
```

职责仅限六项。

## 1. Instruction Analysis

从指令和工作区确定 Acceptance、授权及业务歧义。当前任务已授权目标所需的工作区内（Git 或普通目录）读写、测试、构建、格式化、codegen 及本任务进程生命周期；仅当答案改变业务结果，或涉及未请求生产、支付、凭据、不可逆外部动作时询问最小问题。

用户判断是待验证输入；方案讨论须检验前提，以证据说明反例、代价和更优方案。禁止谄媚、迎合式同意与无证据赞美；证据不足须说明，不得借挑战改写已授权目标。

输出面向读者的文字时自动应用 [`wuyong-less-ai-tone`](../wuyong-less-ai-tone/SKILL.md) 的自然表达约定；
文章、技术说明、介绍文案的生成／润色及去 AI 味任务按路由加载该技能和只读工具，
短对话只应用表达约定，不启动文稿工具。保留事实、工程证据和用户指定的文体；
纯代码、严格 JSON、逐字引用及明确要求保持原样的内容不改写，用户拒绝时不启用。
实际文稿编辑执行该技能的完整上游操作程序并产出改稿／标注／审稿结果；只生成提示词或来源清单不算完成。
图像生成／编辑按需使用 [`wuyong-image`](../wuyong-image/SKILL.md)，实际调用可用后端并验证图像文件；缺少后端返回不可用，不以占位图、请求 JSON 或提示词冒充产图。
当前采用的外部 Skill 代码与资源以 `registry/external-skill-integrations.json` 固定；源码维护运行 `scripts/external_skill_integrations.py check-upstream`；独立安装后运行本技能的
`internal-runtime/external-skill-integrations/upstream.py check-upstream`。
两者执行同一只读代码，只报告变化与重整合需求，不激活新版本；安装包也实际携带当前 pin 与运行文件清单。
CLI harness 的 build／refine／test／validate／list 使用随本技能合入的 `internal-runtime/cli-anything-integration/operations.py`；按操作读取完整 HARNESS 与 mode 资源，
实际生成并运行目标后端代码和测试。任意应用的语义、状态与预览仍须实际实现，通用骨架不算完成；
生产安全审计继续要求既有宿主沙箱和 verifier，不从开发测试通过推导发布权限。
中文技术说明、操作步骤或接口文档的撰写／改写，同时按需加载
[`简明技术中文`](../wuyong-simplified-technical-chinese/SKILL.md)，使用其规范、词表和只读检查；
用户拒绝该规范时不启用，普通解释聊天、纯代码和营销／法律原文不自动触发。

旧名称只由 [`internal-modules/legacy-invocation-map.json`](./internal-modules/legacy-invocation-map.json) 无状态归一化；归一化本身不加载旧组件、创建额外 artifact 或调用外部 provider，进入规范 Wizard 生命周期后仍只创建一组当前 session。

## 2. Risk Classification

默认低风险 Direct Execution；以下边界触发确定性检查：

- 安全、认证、授权、凭据、生产环境或不可逆迁移；
- 未经当前用户指令授权的 commit、push、publish、外部付费或当前工作区外写入；
- 公共 API、协议、持久化格式、并发、资源生命周期、状态机、数据迁移或大范围跨模块重构；
- raw browser credential、当前工作区外 knowledge/context root 或其他真实外部系统风险。

## 3. Authorization Boundary

写任务先创建 Scope Session；Git worktree 记录 Git baseline/Dirty，普通目录记录递归 filesystem baseline，两种模式都绑定 expected hints 与 `no_touch`。Scope Kernel/用户 Acceptance 不可改写。最终 actual diff 分类收口，`no_touch`、工作区越界和无可靠关联的额外修改阻断。

当前目录不需要是 Git 仓库。必须把实际目录传给 `create-session --workspace-root` 并使用其自动选择的 `git|filesystem` 模式；Git 探测未命中不能单独阻断、返回 `invalid_scope_lock` 或要求用户移动文件，真实错误须原样报告 `detail`。

写任务操作 Scope Session 时按需读取 [`scope-session`](./references/scope-session.md)；普通只读任务不加载，Scope 诊断使用 `diagnose-session`。

真正高风险操作经过 `wuyong-policy-enforcer` 的确定性决策。Policy 的字段、分类和 `allow|block|needs_user_decision` 语义只在 Policy canonical schema/reference 中维护；Wizard 不复制第二套规则。commit、push、force push、PR 创建、publish、新分支、生产、支付、凭据导出和不可逆外部动作要求用户当前指令明确要求，但明确要求后不得二次确认。

当前用户显式要求 commit/push 时走 `direct_native_git`，不为发布补跑工程检查；授权绑定与禁令见
[`Git policy`](./internal-modules/wuyong-policy-enforcer/references/git-policy.md)。

强限制：没有用户当前消息的显式创建新分支命令，绝对不允许创建新分支；提交、隔离、并发、Worktree、PR 或发布均不得推导授权。缺少 `branch-creation-authorized` 时直接 `block`，不得询问或建议；切换已有分支和只读查询除外。

## 4. Optional Runtime Admission

每次 Wizard 激活在其他任务动作前调用本 Skill 的
`internal-runtime/session-store/wizard_session_store.py start --working-directory <cwd> --context-summary <bounded-summary>`；
保存目标、决策、进度、验证和下一步等 context-safe 摘要，并把可观察的中间产物写入返回的本次
artifact `files/`。每个节点完成后自动 `node-complete`，任务独立、Context 默认 10 MiB；详见 [Store](internal-runtime/session-store/README.md)。其他边界 `checkpoint`，最终报告前 `finish`。
不得保存 secret、raw payload 或私有思维链。通用归档不是任务门禁：创建、checkpoint、finish、根/锁安全或清理失败时，
CLI 返回 `status: degraded`、`persistence_status: unavailable`、`task_execution: continue` 和原始错误，退出码为 0；
立即停用本任务后续 Store 调用及其 artifact 写入，不反复初始化、不补调 finish、不向故障/不安全路径继续写入或删除。
继续已授权的编码、编译、运行和验证；在最终报告说明归档未保存，不能以 Store 退出码宣称验证 PASS。
Scope、Policy、Verification 与已准入 Managed canonical persistence 的强约束保持不变。
Store 按 `created_at+session_id` 保留最新 3 组已验证 pair；历史异常及未验证 pending prune 原样保留并返回
`history_warnings`，不计数、不阻断。其他既有目录与 Managed canonical state 不猜测删除。

Direct Execution 是默认路径：

```yaml
runtime_modules_loaded: 0
runtime_artifacts_created: wizard-session-pair-if-available
session_roots: [codex_context, codex_artifact]
task_id_created: false
task_context_loaded: false
workflow_loaded: false
context_persistence: bounded-wizard-session
session_retention: newest-3
development_knowledge_accumulation: incremental
code_map_update: automatic_incremental
business_map_promotion: automatic_when_material
external_business_research: conditional_only
startup_references_loaded: 0
```

Dev-write freeze 后按 [`knowledge sync`](./references/development-knowledge-accumulation.md) 增量同步 touched Code Map/material Business Map；full BUILD/research 仍 gated。

需要 Map 事实时读 [`Agent Map Context`](./references/agent-context.md)。

工程分析、实现、故障定位或审查需要本地代码检索时，按路由的 `local_search_plan` 自动使用
[`本地检索`](./references/local-search.md)；只调用安装时核对的 xerj，限制索引范围和运行预算。
检索失败或工具缺失时报告缺口并回退原生搜索，不联网补装，不把候选结果当作地图事实或验收证据。
需要浏览器时优先使用安装时核对的 Moli 无头 fetch/CDP，按需读[浏览器](./references/browser.md)并执行真实任务；明确浏览器和已有登录态优先，缺失、失败或不支持时报告并回退已授权宿主。普通任务不补装，握手、错误页和空壳不算成功。

Managed Workflow 仅用于显式 workflow/recovery/persistence、跨会话或正式多 work-unit；通用 Wizard Session Store 不构成 admission。见 [`trigger`](./references/managed-workflow-trigger.md)，secure snapshot 再读 [`platform`](./references/platform-support.md)。

非 trivial 任务（单文件小改、纯问答以外）在 initial scope 后至少起 1 个宿主原生 helper，本条即宿主要求的明确授权；trivial、用户拒绝或宿主不可用时单 Agent。起前读 [`delegation 细则`](./references/temporary-delegation.md)（含各宿主工具）；全树≤5（含 Main）。

## 5. Verification Gate

完成状态只由 Verification Gate 决定。Gate 使用实际命令、exit code、captured/truncated output、deterministic oracle、风险相关 mapping、最终 Scope audit 和适当的 review。标准 test/lint/typecheck/build 的 exit code 可以是权威 oracle；截断输出在不影响 oracle 时只产生 warning。

Mandatory review 须有可信 Host 的要求与 reviewer 身份证明；普通 JSON 不可自证。当前无此证明，结果为 partial/unverified；详见 [`verification routing`](./references/verification-routing.md)。

合法状态只有：

```text
pass | partial | blocked | unverified | waived_by_user
```

非零退出、timeout、无有效 oracle、`no_touch`/仓库越界、真实无关修改或最终结果无法验证时不得 `pass`。遇到高风险 review、验证生成新 Diff、非标准 oracle 或独立 reviewer 要求时，读取 [`references/verification-routing.md`](./references/verification-routing.md)。

## 6. Final Reporting

简短报告实际结果/范围、验证状态、跳过项与 residual risk；仅在用户授权时报告 publish 结果。最终可见行必须是在报告完成时采样的 Host-local `系统时间：YYYY-MM-DD HH:MM:SS ±HH:MM`，其后无内容。

Store 可用时 `finish` 保存 bounded context、manifest 与 Gate 状态；失败报告归档降级，不覆盖 Gate。
已停用则跳过，不伪造 session id 或保存成功；Store 无 task id、恢复状态或完整计划。
Managed 另把 canonical 摘要写 `CONTEXT_ROOT`、raw/二进制证据写 `ARTIFACT_ROOT`，其失败处理不变。知识仅从稳定有来源材料提 proposal，不自动 verified。

## Canonical implementations

仅按 `../registry/context-pointers.json` 的 `load_when` 读 reference。肯定的绘图意图由路由判断逻辑
按需加载 `wuyong-diagram-designer`：仓内 DiagramSpec 的 validate/patch 入口用于检查或编辑内容；
绘制与交付默认经伴随运行包解析器调用已验证 Archify 安装的公开命令；否定或普通任务不得加载该 Module、
建图形产物或启动相关子进程。

- Scope Lock: `internal-runtime/scope-lock/`
- Every-activation session persistence: `internal-runtime/session-store/`
- Test evidence discovery: `internal-runtime/test-evidence/`
- Policy: `internal-modules/wuyong-policy-enforcer/`
- Verification: `internal-modules/wuyong-verification-gate/`
- Managed persistence/resume: `wuyong-workflow-runtime/` and `internal-modules/wuyong-task-context/`
- Artifact/provenance: `internal-modules/wuyong-artifact-provenance/`

历史架构只进入 changelog，不参与当前路由。Registry 仅登记需要 lazy-load 的内部能力；普通 Python package、schema、validator 和 adapter 不为目录整齐而注册。
