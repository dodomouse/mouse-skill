# Wuyong Task Wizard

`$wuyong-task-wizard <task>` 是工程任务唯一公开入口。它为 GPT-5.6 Sol 及更强模型提供用户
专属约束和确定性检查，不教授普通分析、计划、拆分、编码、调试、review 或总结方法。

## 六项职责

1. Instruction Analysis
2. Risk Classification
3. Authorization Boundary
4. Optional Runtime Admission
5. Verification Gate
6. Final Reporting

核心合同：

```yaml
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

普通任务只加载本入口和未注册 Session Store，不加载内部 Module，也不创建 task id、Managed
snapshot 或 workflow state：

```text
理解目标 → 建立最小写入边界 → 原生执行 → 真实验证 → 简短报告
```

每次激活都会在调用时工作目录下创建成对的
`codex_context/wizard-sessions/<session_id>` 与
`codex_artifact/wizard-sessions/<session_id>`。每个任务独立保存 Context，默认限额为 10 MiB。
每个节点完成后由 Host 自动调用 `node-complete`，记录节点进度和安全摘要；超限裁剪最早记录并报告数量。
`current-context.md` 保存最新上下文，`state.json` 保存节点历史和容量设置。
中间产物进入本次 artifact `files/` 并由 manifest 绑定；按 `created_at + session_id` 只保留最新
3 组。清理只作用于 marker 完整匹配的 Session Store 目录，不迁移或删除其他既有内容，也不把
普通 session archive 冒充 Managed resume state。通用归档失败时 CLI 明确返回 `degraded`、
`persistence_status: unavailable`、`task_execution: continue` 与原始错误，退出码 0；停用本任务后续
Store 调用和 artifact 写入，继续已授权工程执行。归档失败不覆盖真实验证结果，不改变 Scope、Policy、
Verification 或 Managed 持久化约束。

需要现有实现、业务语义或外部领域规则时，Wizard 可按当前 task/assignment 生成 Agent Map
Context：从已有 Code Map、Business Map `CONTEXT.md` 与 Business Knowledge Review Pack 只读裁剪，
Main 默认 1000 token、helper 默认 500 token。输出绑定来源 digest/freshness/coverage 和
shown/total/truncation/gaps，只在 stdout/内存存在；不创建 Task Context、Map 或 artifact，不启动
BUILD/refresh/research/network。普通 README、格式化等无关任务不查询，缺失或陈旧时回退到窄源码读取。

写入由 `internal-runtime/scope-lock/` 记录真实工作区 baseline：Git worktree 使用 Git evidence，
普通目录使用递归 filesystem evidence；最终基于 mode-bound workspace actual diff 检查 `no_touch`、
工作区边界和无关范围漂移。它不审批每个文件，也不为 Dirty Patch 或必要支持
文件要求 waiver/expansion。高风险动作由
`internal-modules/wuyong-policy-enforcer/` 决定；完成状态由
`internal-modules/wuyong-verification-gate/` 决定。

当前目录不要求是 Git 仓库。调用 `create-session --workspace-root <cwd>` 时由 Runtime 自动选择
`git|filesystem`；发现普通非 Git 目录必须继续建立递归文件系统基线，不能仅因此返回
`invalid_scope_lock` 或要求用户移动文件。

当前 user message 明确要求 commit/push 后，Wizard 只绑定并执行相应原生 Git 动作，不为发布补跑
Verification、Scope finalization、review/test 或 `safe_commit.py`；force push 与 PR 创建分别要求当前用户明确授权，新分支仍遵循显式创建指令限制。

强限制：没有用户当前消息中的显式创建新分支命令，绝对不允许创建新分支。提交代码、隔离工作、并发协作、Worktree、PR 或发布流程都不能推导该授权；缺少 `branch-creation-authorized` 时必须直接 `block`，不得询问或建议创建分支。切换已有分支和只读查询不属于创建新分支。

通用三次 session archive 本身不触发 Managed admission。只有显式 workflow/bounded recovery/
persistence、跨会话恢复，或多个需要协调的真实独立
work units 才准入 `wuyong-workflow-runtime` 与 Task Context。Managed Runtime 保留 CAS、lease、
path conflict、failure fingerprint、unknown outcome reconciliation 和 artifact links。迭代、同一失败
与无进展计数只触发 re-plan/补证据；普通本地可逆任务不会因固定次数硬停。

## 文章自然表达

文字输出默认使用 [去 AI 味技能](../wuyong-less-ai-tone/SKILL.md)：按段落含义减少中文套话、
重复句式和翻译腔，保留事实、引用、代码与必要限定。独立技能提供只读扫描和修订字面保护检查，
从根版本注册表安装，无须 mouse-writer 或额外模型服务。短对话只应用表达约定，不启动工具，
工程汇报保留验证状态；表达零命中不等于自然、事实正确或通过 AI 检测。

## 遗留输入

退役调用名由 `internal-modules/legacy-invocation-map.json` 集中归一化。它们没有独立目录、
不会加载旧 Skill、不会创建额外 artifact 或第二套生命周期，也不会增加用户确认；归一化进入
Wizard 后仍创建一次规范 session archive。当前文档不再推荐这些名称。

## 平台与恢复

Task Context 在 POSIX 使用 anchored `dir_fd`/no-follow 访问；Windows 使用逐级 verified parent
handle、reparse-point 拒绝、named mutex、CAS 与 handle-based atomic replace。Resume 只读验证
这份 canonical snapshot，不维护第二套状态。

## 怎样让助手核实一项判断

给出你看到的现象、实际入口和希望保留的边界。下面三种说法可以直接使用，无需记住其他命令。

- “先查清为什么导出仍是旧标题。请区分现有行为和当初的设计取舍，先别改文件。”
- “两次改模板都没用。先查 CLI 到底读了哪个文件，再修复并用原命令复验。”
- “两个助手都说导入更快了。请核对写入量和失败数，再判断是否值得切换。”

这些情况按需查[证据核对](references/evidence-checks.md)。无需安装 Cursor 插件。只要求解释时不改项目。任务包含修复时，在原授权范围内继续。

### 设计来源

对照 [cursor/plugins 固定版本](https://github.com/cursor/plugins/tree/572c11662fb2a377c3704d21a73bd0ab1034459f) 的本地源码。以下目录各附 MIT 许可，仅借鉴方法，使用本地规则和工具。

| 参考位置 | 在 Wizard 中的取舍 |
|---|---|
| `pstack/skills` 下的 why、sharpen、interrogate、principle-attack-the-premise、correct | 区分历史依据和推断，遇到冲突或重复失败查反例，反复纠正的错误用真实样例检验。 |
| `pstack/skills` 下的 blast-radius、principle-prove-it-works、principle-make-operations-idempotent | 在真实入口核对兼容假设，重试前查清上次操作是否生效。 |
| `pstack/skills/benchmark-checklist`、`pstack/skills/poteto-mode/playbooks/eval.md` | 先检查工作量和输出是否相当，再比较耗时或技能效果。 |
| `agent-compatibility`、`cli-for-agent`、`dyl-stack` | 从安装副本和用户实际操作的界面复核。 |
| `advisor`、`orchestrate` | 只传解决争议所需的可核验证据，主代理复核。 |

沿用宿主选择、现有委派上限、归档和 Git 授权。没有引入指定模型、自动分支、自动发布或额外的历史采集。

## 安装与验证

安装器发布当前 Registry 中的公开 Skill、按 route lazy-load 的内部能力，以及 Diagram Capability
使用的固定 Archify 工作树。Archify 安装到实际 Skill 根下的隐藏目录
`.wuyong-third-party/archify`，不会成为新的公开 Skill。版本事实源是根级
`wuyong-skill-versions.md`，内部能力事实源是 `internal-modules/registry.json`；生成 capability
registry 不是版本权威。

```powershell
py -3 scripts\validate_skills.py
py -3 scripts\wuyong_skill_versions.py verify
py -3 -X utf8 -B scripts\sync_wizard_routing_runtime.py.source --check
py -3 scripts\validate_skill_capabilities_source_adapter.py.source
py -3 scripts\build_internal_module_registry.py --check
py -3 -X utf8 -B scripts\build_skill_capability_registry_source_adapter.py.source --check
py -3 scripts/run_all_checks_protected.py --mode quick
```

上述 healthcheck 命令是 Windows SafeNet 正式入口；POSIX/Linux/macOS 使用
`python3 scripts/run_all_checks.py.source --mode quick`。

更具体的字段合同只在各 canonical owner 的 schema、README 和脚本中维护，Wizard 不复制。
