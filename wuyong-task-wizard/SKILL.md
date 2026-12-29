---
name: wuyong-task-wizard
description: 吴勇工程任务的唯一公开入口；为强 Agent 模型提供指令分析、风险授权、按需运行时准入、确定性验证和结果报告，不规定模型如何思考或实施。
---

# Wuyong Task Wizard

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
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

## 1. Instruction Analysis

每次激活先运行 `internal-runtime/session-store/wizard_session_store.py start --working-directory <cwd> --context-summary <bounded-summary>`。下文的归档降级规则从这一步生效。

从指令和工作区确定目标、验收与授权，默认 Direct Execution，不展示路由菜单。仅在答案改变业务结果或涉及未授权的高风险操作时问最少的问题。用户判断是待验证输入，按证据说明反例、代价、更优方案和不确定性。禁止谄媚、迎合式同意与无证据赞美，不擅改目标。
只问原因时保持只读，区分当前行为和历史动机。技术争议影响决策、两种修法基于同一前提仍在同处失败、用户反复纠正同类错误、验收入口不一致、外部结果未知或要量化改进时，按需查[证据核对](references/evidence-checks.md)。
旧名称仅由 [legacy map](internal-modules/legacy-invocation-map.json) 无状态归一化，不触发旧组件、额外归档、确认或外部调用。

## 2. Risk Classification

安全、认证授权、凭据、生产、工作区外写入、外部付费、发布和不可逆动作须检查权限。公共 API、协议、持久化格式、并发、资源生命周期、状态机、数据迁移和大范围跨模块重构须按风险验证和审查。

## 3. Authorization Boundary

目标所需的工作区内读写、测试、构建、格式化、codegen 与任务进程管理已授权。写前按 [Scope Session](references/scope-session.md) 用实际目录执行 `internal-runtime/scope-lock/scope_guard.py create-session --workspace-root <cwd>`。当前目录不需要是 Git 仓库。自动记录 Git HEAD、分支与 Dirty 或递归文件基线，绑定预期路径提示与 `no_touch`。不得改写 Kernel 或用户验收。诊断用 `diagnose-session`，原样报告错误 `detail`。

高风险操作由 `internal-modules/wuyong-policy-enforcer/` 判定 `allow|block|needs_user_decision`。commit、push、force push、PR 创建、publish、新分支、仓外写入、生产、支付、凭据导出及不可逆外部动作须用户当前指令授权，明确要求后不得二次确认。显式 commit/push 依 [Git policy](internal-modules/wuyong-policy-enforcer/references/git-policy.md) 用原生 Git，不为发布补跑检查。
没有用户当前消息的显式创建新分支命令，绝对不允许创建新分支。缺少 `branch-creation-authorized` 直接 block，不推断、不询问、不建议。

## 4. Optional Runtime Admission

**归档**　复用 start 返回的 session。每个节点自动 `node-complete`，其他重要边界 `checkpoint`，报告前 `finish`。摘要限 10 MiB，可观察产物放本次 artifact 的 `files/`，禁存秘密、原始载荷和私有推理。[Store](internal-runtime/session-store/README.md) 保留最新三组有效记录，历史异常原样保留并报告 `history_warnings`。
任一步归档失败或返回 `degraded` / `persistence_status: unavailable`，即使退出码为 0 也停用本任务所有后续 Store 操作及相关写入。不重试、不补 finish、不清理故障路径。继续已授权任务，报告原始错误和归档缺失。归档不能代替验证或 Managed 持久化。

**委派**　非 trivial 任务在 initial scope 后至少请求 1 个宿主原生 helper，本条即明确授权。先读[委派规则](references/temporary-delegation.md)，全树含 Main 最多 5 个。单文件小改、纯问答可单 Agent，用户拒绝或宿主不可用时按规则回退。

**Managed Workflow**　仅显式 workflow/recovery/persistence、跨会话恢复或需正式协调的多个 work units 按[准入规则](references/managed-workflow-trigger.md)启用。安全快照见[平台支持](references/platform-support.md)。由 Workflow Runtime 和 Task Context 保管 canonical state，摘要进 CONTEXT_ROOT，原始证据进 ARTIFACT_ROOT，持久化失败须阻断。

**按需调用**　按 `registry/context-pointers.json` 的 load_when 读取对应材料。

- 路由选中时读取 [Map 上下文](references/agent-context.md) 或按 `local_search_plan` 执行[受管 xerj 检索](references/local-search.md)。报告覆盖缺口，失败回退原生搜索，候选须核对源码。
- [浏览器](references/browser.md)服从用户指定和已有登录态，否则优先受管 Moli，失败报告并回退已授权宿主。普通任务不联网补装工具。
- 面向读者的文字遵循[自然表达](../wuyong-less-ai-tone/SKILL.md)，短对话不启动文稿工具。实际文稿按路由执行完整编辑程序，中文技术文稿另按需用[简明技术中文](../wuyong-simplified-technical-chinese/SKILL.md)。尊重拒绝和指定文体，保留事实、证据、代码、严格 JSON 和原样内容。
- [图像](../wuyong-image/SKILL.md)须实际生成并验文件。只有肯定绘图意图才按[绘图规则](references/diagram-activation.md)启用 wuyong-diagram-designer。缺后端如实报告，不用占位物代替交付。
- CLI harness 按[集成说明](internal-runtime/cli-anything-integration/README.md)用同目录 `operations.py` 加载对应模式、执行真实后端和测试，保留生产沙箱和 verifier 要求。仅检查上游时运行 `scripts/external_skill_integrations.py check-upstream`，独立安装用 `internal-runtime/external-skill-integrations/upstream.py check-upstream`，只报告不升级。

## 5. Verification Gate

完成状态仅由 `internal-modules/wuyong-verification-gate/` 判定。记录真实命令、退出码、输出完整性、oracle、风险映射和审查。标准检查可用退出码，截断不影响判定时记 warning。开发改动冻结后按[知识同步](references/development-knowledge-accumulation.md)增量处理。最终 Scope audit 按实际 diff 分类，阻断越界、触碰 `no_touch` 和无关改动。

高风险、验证生成新 diff、非标准 oracle 或独立评审见[验证规则](references/verification-routing.md)。强制评审缺可信宿主要求或身份凭据时只能 partial/unverified。非零退出、超时、无有效证据或范围阻断不得 pass。

## 6. Final Reporting

报告实际变更、验证状态（pass | partial | blocked | unverified | waived_by_user）、跳过项与剩余风险。仅授权时报告发布结果。最后一行在报告完成时采样宿主本地 `系统时间：YYYY-MM-DD HH:MM:SS ±HH:MM`。
