# AGENTS.md

## 仓库定位与入口

本仓库维护吴勇自管理的根级 `wuyong-*` Codex skill 及其确定性运行支持。先读
`README.md`；只有 Claude Code 专属任务才读 `CLAUDE.md`。

仓库面向强自主工程模型：

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, stronger-successor-models]
weak_model_compatibility: best-effort
```

不要用 Skill 重复教授普通分析、计划、拆分、接口设计、测试整理、环境诊断、review、并发
选择或总结方法。Skill 只承载用户规则、确定性保护、持久化、宿主适配、外部访问和真实证据。

## 工程地图合同

任何写入前，除本文件与 `README.md` 外，必须阅读：

- `docs/project-map/README.md`
- `docs/project-map/CODE_STRUCTURE_MAP.md`
- `docs/project-map/CODE_LOGIC_MAP.md`
- `docs/project-map/BUSINESS_FUNCTION_MAP.md`
- `docs/project-map/CHANGELOG.md`

首次 Scope Lock 必须纳入 `docs/project-map/CHANGELOG.md` 和受影响的地图。拓扑或事实源变化
更新结构图；执行、授权、状态或验证流变化更新逻辑图；用户可见能力和边界变化更新业务图。
即使正文无变化，也在 CHANGELOG 记录审查范围、理由、验证命令与提交引用。地图只投影当前
事实，历史仅进入 CHANGELOG。

## 公开入口

唯一公开任务入口是：

```text
$wuyong-task-wizard <task>
```

唯一恢复别名是 `$wuyong-task-resume [<task_id>]`。它只读校验当前工程 canonical snapshot，
并回到同一 Wizard 生命周期；不是第二套状态机，也不是 Codex 原生 `/resume`。

Wizard 恰好负责：Instruction Analysis、Risk Classification、Authorization Boundary、
Optional Runtime Admission、Verification Gate、Final Reporting。普通任务由模型原生执行；
不得展示 route 菜单或要求用户选择内部能力。

退役调用名与外部 provider 标记仅由 `internal-modules/legacy-invocation-map.json`
无状态归一化，不加载旧 Skill、不创建 artifact、不增加确认或生命周期。

## 默认 Direct Execution

普通分析、bugfix、小功能、单模块、文档、测试及依赖清楚的中等任务采用：

```text
Instruction Analysis → Risk/Authorization → Native Execution → Verification Gate → Final Reporting
```

Direct Execution 不创建 task id、`codex_context`、`codex_artifact`、runtime ledger、worktree，
不加载 Managed Workflow、Task Context、habit、correction 或 knowledge Module，也不例行启动
reviewer。没有真实业务歧义或风险边界时保持 0 次额外确认；每项任务最多 10 次用户交互。

写任务必须在首次写入前通过
`wuyong-task-wizard/internal-runtime/scope-lock/scope_guard.py create-session` 从真实 Git
状态记录 HEAD、Dirty Patch、预期写路径、递归 roots 与 `no_touch`。范围权限使用仓库相对
POSIX 路径。任务前 Dirty File 默认阻断；只有目标明确且可证明原 Patch 完整保留时才能继续。
Material Expansion 必须写入前绑定用户授权，不能事后创建新 Session、补授权或用同文件内
无关整理绕过。Scope Lock 的 schema/README 是范围规则唯一事实源。

## Managed Workflow

仅在用户显式要求 workflow、bounded recovery 或持久化，任务需要跨会话恢复，或存在多个
必须协调的真实独立 work units 时准入。固定停止规则：

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
```

Canonical state、CAS、lease、failure fingerprint、unknown outcome reconciliation、path conflict、
worker identity、result reconciliation 与 artifact links 由 `wuyong-workflow-runtime` 持有。
Task Context 只保存轻量索引、resume、lease、registry、snapshot 和链接。Managed Workflow 的
`CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context` 只放摘要、handoff、manifest 和链接；
`ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact` 放 raw log、trace、截图、视频、JSON dump
与二进制。持久化失败必须 fail closed；Direct Execution 对两根目录零写入。

并发只用于无共享写状态或路径冲突的 work units。共享写路径必须串行化；无 delegation 的宿主
自动回退单 agent。Worker 必须绑定唯一 ownership、acceptance、`assignment_id` 与 Host 报告的
agent identity reference，不 commit、不 push；Runtime 只校验该引用的结构和状态绑定，不认证
caller provenance，也不把它视为 Host attestation。Worker 结果不能替代 Verification Gate。

## 不可弱化的强约束

- 永久禁止 force push；未经当前指令授权，阻断 commit、push、publish、仓库外写入、生产变更、
  不可逆迁移、外部费用和凭据写入。确定性决策只使用 `allow|block|needs_user_decision`。
- 不得创建 PR。未经用户当前指令明确要求，不创建新分支，也不得询问或推动创建。本仓库维护
  默认且必须提交到 `main`；该规则不得传播到其他仓库。
- 不把 secret、token、cookie、密码、私钥或私有 session 材料写入仓库。
- 禁止浏览器启动 OpenTest/AutoTest 页面。只允许既有桌面客户端、用户指定的 `OpenTest.exe`、
  既有 REST/gRPC/CDP 或项目后端 adapter；状态检查先看进程、端口、health。
- 永久禁止“诊断门禁”。诊断只采集和报告证据，不得改变产品状态或冒充验收 PASS。
- Scope、Policy、Verification 不能退化成模型自觉或纯提示词。

统一 Policy 的分类、优先级和决策格式以
`internal-modules/wuyong-policy-enforcer/` 的 schema 与 engine 为事实源。Scope Lock 保持独立。

## Verification Gate

发现并运行项目原生 test、lint、typecheck、build 或其他验收命令，记录 exit code、完整/截断
状态、oracle type/status、source/test mapping、Changed File/Acceptance mapping 与 scope compliance。
`exit_code=0` 但无有效 oracle、输出截断、缺 Acceptance mapping 或 scope review 失败均不得 PASS。
状态只允许 `pass|partial|blocked|unverified|waived_by_user`，waiver 不等于 pass。

公共 API、协议、持久化格式、安全、认证/授权、并发、资源生命周期、状态机、数据迁移、广泛
跨模块重构、release/merge readiness 或用户明确要求时，必须使用固定真实 diff 的 fresh-minimal
独立 review。普通小改动由实施者检查真实 diff 与相关测试。Verification Gate 的 canonical
schema、review bundle 与 mapping validator 位于 `internal-modules/wuyong-verification-gate/`。

有 Diff 时，命令前后都从真实 Git 状态计算 `actual_changed_files` 和 `task_diff_sha256`；漏报、
虚报、未映射、`no_touch`、未授权 Dirty、未授权扩围，以及验证过程新增/删除/改写文件均阻断
PASS。计划、cache、worker 报告、自审或 checklist 不是完成证据。

## 仓库边界与一致性

根级公开 skill 以 `wuyong-skill-versions.md` fenced JSON registry 为版本事实源；每项必须包含
`SKILL.md`、`VERSION`、`skill.capability.json`。内部 lazy-load 能力以
`wuyong-task-wizard/internal-modules/registry.json` 的机器源为事实源。普通 package、schema、
validator 和 adapter 不为目录整齐而注册 Module。修改遵循 `CUSTOM_SKILL_SPEC.md`。

删除或合并组件必须同步源码、脚本、schema、template、installer、registry、capability、版本、
测试、调用方、生成产物和文档；不保留空壳 Module，不用删除断言换取通过。历史内容可在
changelog、审计报告或 legacy normalization 中保留旧名称，但不得参与当前路由。

## Git、验证与输出

默认不 commit/push；用户点名即只授权点名动作。本仓库提交必须位于 `main`，禁止 force push
和 PR。不得覆盖或清理用户已有 Dirty Patch。

先发现仓库正式验证入口。广泛变更至少运行：

```bash
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_internal_module_registry.py --check
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_all_checks.py --mode full --format json --summary-only
```

Windows 因 SafeNet 保护字节无法直接扫描时，使用等价参数的
`py -3 scripts/run_all_checks_protected.py`；该 wrapper 不放宽测试。无法运行另一平台专项测试时，
只能记录 SKIP，不得伪造 PASS。

最终答复默认使用简体中文，列出实际变更、验证命令与结果、地图影响及剩余风险。未验证项明确
标记 `unverified`。
