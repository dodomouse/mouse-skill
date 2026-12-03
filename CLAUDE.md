# CLAUDE.md

## 读取顺序

Claude Opus（Claude Code）进入本仓库时先读 `README.md`，它是 AI 入口和导航文档；然后读取本文件（Claude 宿主适配绑定）。仓库存在 `CLAUDE.md` 时 Claude Code 默认不加载 `AGENTS.md`，因此下一行导入唯一权威规则文件（Gemini CLI / Antigravity 宿主适配另见 `GEMINI.md`）：

@AGENTS.md

使用短上下文并按需加载信息，不得在启动时扫描全部 `wuyong-*` skill。

## 模型基线

本仓库同时面向 `Codex`、`Claude Opus（Claude Code）` 与 `Gemini（Gemini CLI / Antigravity）`，遵循统一强模型基线：

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - claude-opus
  - gemini
  - stronger-successor-models
weak_model_compatibility: best-effort
```

不得为了补偿弱模型而增加低颗粒认知流程。执行合同应聚焦边界、真实工具使用、证据和验证。

## Wizard 与默认执行

`wuyong-task-wizard` 是唯一公开任务入口，恰好承担六项职责：

1. Instruction Analysis
2. Risk Classification
3. Authorization Boundary
4. Optional Runtime Admission
5. Verification Gate
6. Final Reporting

用户直接描述目标（Claude Code 中调用 `/wuyong-task-wizard <task>`、恢复 `/wuyong-task-resume [<task_id>]`，兼容 `$wuyong-*` / `@wuyong-*`；安装支持 `--scope claude-home` 即 `${CLAUDE_CONFIG_DIR:-~/.claude}/skills` 或共享 `--scope user` `~/.agents/skills`）。不得展示固定公开菜单，也不得要求内部 route 或工具名称。

原生强模型执行是默认执行者。普通只读分析、healthcheck、单个 bugfix、小功能、单模块或文档修改、普通测试工作，以及清楚的中等任务使用 Direct Execution。

Direct Execution 表示：

- 只在内部形成必要计划，不显示、不保存，也不请求批准；
- 不创建任务编号、Managed snapshot 或 runtime ledger；每次 Wizard 激活只在工作目录的 `codex_context/wizard-sessions` 与 `codex_artifact/wizard-sessions`（跨宿主稳定的工程本地目录名）保存一组 bounded Session Store 归档，保留最新 3 组，归档失败不阻断任务；
- 连续完成仓库范围内的修改和本地验证，0 次额外确认；
- 默认不启动 Managed Workflow、reviewer agent 或 worktree；
- 只有真实业务歧义或实质风险边界需要用户决策时才询问。

Direct Execution 可按当前 task/agent assignment 只读查询项目已有 Code Map、Business Map
`CONTEXT.md` 与 Business Knowledge Review Pack，并把确定性、预算受控的小切片作为 Agent Map
Context。该切片只在内存/标准输出存在，不等于 Managed Task Context，不创建或刷新 Map、不联网、
不写 `codex_context`/`codex_artifact`；缺失、陈旧、部分覆盖、盲区与截断必须诚实标注。

大型工作默认也不得插入单独的执行前规划阶段。仅在用户明确要求计划、必须披露风险或跨仓库范围、必须定义真实并行 ownership、需要跨会话恢复，或长任务需要方向性进度时展示短计划。

## 托管工作流（Managed Workflow）与 agent

每次 Wizard 激活中，非 trivial 任务在 initial scope 后至少用 `Agent` 工具（旧名 `Task`）起 1 个 helper：只读调研用 `Explore`，独立实现或验证用 `general-purpose`。这条规则就是本仓库对 subagent 的明确要求，不再询问用户。trivial（单文件小改、纯问答）或用户明确要求单 Agent 时保持单 Agent。没有可拆分实现时，用只读 helper 做影响面、独立验证或 diff 复核。整个 task tree 同时最多 5 个 agent（含 Main）。细则见 `wuyong-task-wizard/references/temporary-delegation.md`。

仅在显式 workflow、bounded loop 或持久化请求、跨会话恢复、多个真实独立且需要协调的 work units，或带持久化证据的有界恢复中使用 Managed Workflow。Direct Execution 不创建 Managed state；通用 Session Store 归档不构成 Managed admission，也不提供恢复能力。

并发只用于没有共享写状态或路径冲突的独立 work units。每次派发必须绑定 owned paths、dependencies、acceptance criteria、唯一 `assignment_id`，以及真实的 `runtime_agent_id` 或 `spawn_call_id`。

没有真实 delegation 能力时，自动由单 agent 继续执行。只有用户明确把真实并行设为硬前提时才报告 `blocked`。不得把角色扮演或同会话模拟表示为真实 subagent 证据。Worker agent 不 commit、不 push。

## 工程行为

处理 bug 时，在推测修复前先复现失败或建立可信失败信号。每次验证一个主要假设，完成最小安全修复，并运行回归验证。

发现并复用项目原生测试结构，不强制统一的 `test/` 根目录。原生结构可以是 `tests/`、`test/`、`src/test/java/`、`src/test/kotlin/`、`*.spec.ts`、`*.test.ts`、`*_test.go`、Rust inline tests、CMake test targets 或 `*.Tests` projects。

行为修改按实际风险建立相关 source/test 或替代验证证据；文档、配置、图形、小型重命名和其他
不适用 source/test 配对的修改不因缺形式化 mapping 而失败。`waived_by_user` 仍不得描述为
verified 或改写成 pass。

普通小改动由实施者自审 diff、相关测试和明显影响。公共接口或协议、持久化格式、安全/认证/权限、
并发或资源生命周期、数据迁移、大范围跨模块重构、合并/发布准备建议 fresh independent review；
宿主不支持真实 fresh reviewer 时，以 self-review、targeted tests 和 residual-risk note 继续完成。
只有用户当前指令明确把独立 reviewer 验收设为硬条件时，缺少真实独立 review 才阻断完成。

`Superpowers` 只作为遗留输入标记处理：

```yaml
legacy_request: superpowers
normalized_to: wizard-strict-execution
external_provider_called: false
```

归一化后遵循当前 Wizard 合同，不建立独立的 Superpowers 执行路径或依赖。

## 仓库边界

本仓库只维护根级 `wuyong-*` skill 源码，具体清单以 `wuyong-skill-versions.md` 为准。不得创建、恢复或搜索非 `wuyong-*` 本地 skill 源码。外部 Skill 的代码只能按 `CUSTOM_SKILL_SPEC.md` 的采用规则合入：以 `registry/external-skill-integrations.json` 为现役清单，放在所属 `wuyong-*` 的非发现目录，保留许可证、署名、固定提交和逐文件摘要，不成为第二个公开入口。

Architecture Intelligence 使用一个根级公开 `wuyong-architecture` Skill 与 8 个按需 operation reference。Business Map、Code Map、Architecture、Workflow Runtime、Verification Gate 分别拥有业务事实、当前实现事实、目标架构意图、执行持久化和完成判定；不得互相覆盖事实源或复制生命周期。

三类 Map 可通过 Wizard 的 Agent Map Context 被按任务裁剪消费；该投影不改变各自 authority，
也不将 Map provider 视为激活了三个完整 Skill。

`wuyong-skill-versions.md` 中的 fenced JSON registry 是版本 source of truth，其次是各 skill 的 `VERSION`。`registry/wuyong-skill-capabilities.json` 是生成的 metadata。

变更必须小而明确。保持 README 的第一 AI 入口角色；`AGENTS.md`（权威规则事实源）、`CLAUDE.md`（Claude Opus / Claude Code 绑定）和 `GEMINI.md`（Gemini CLI / Antigravity 绑定）是宿主执行规则文件，不替代 README。不得写入 secret、credential 或私有 session 材料。

原始日志、终端 transcript、trace、截图、视频、JSON dump 和二进制证据不得写入 Markdown context。持久化 route 把摘要、handoff、manifest 和链接放入 `CONTEXT_ROOT`，把原始证据放入 `ARTIFACT_ROOT`。

## 验证

纯文档变更使用根级 healthcheck：

```bash
python3 scripts/run_all_checks.py.source --mode quick
```

Windows SafeNet 环境使用受保护入口，并保留等价参数：

```powershell
py -3 scripts/run_all_checks_protected.py --mode quick
```

更广泛的变更使用匹配的检查：

```bash
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities_source_adapter.py.source
python3 scripts/build_skill_capability_registry_source_adapter.py.source --check
python3 scripts/sync_wizard_routing_runtime.py.source --check
python3 scripts/source_pair_consistency.py
python3 scripts/build_internal_module_registry.py --check
python3 scripts/run_trigger_eval_selftest.py.source
python3 scripts/run_routing_consistency_selftest.py.source
python3 scripts/run_all_checks.py.source --mode full --format json --summary-only
```

Windows SafeNet 环境对应执行：

```powershell
py -3 scripts/run_all_checks_protected.py --mode full --format json --summary-only
```

存在 diff 时，在最终收口前检查其影响。完成声明必须列出实际运行的命令和结果。未运行验证时写明 `unverified`；不得把 partial、blocked、failed、waived 或缺少证据描述为 pass。

## Git 策略

默认不 commit、不 push。除非用户直接要求创建分支，否则不得创建分支。本仓库只维护 `main`，提交必须位于 `main`。force push 与 PR 创建分别要求当前用户明确授权。

用户直接要求 commit、push 或两者，即只授权所点名的动作和范围。仅在 package 含义不清、包含未授权路径，或请求动作未获授权时再次询问。

## 完成答复

最终答复默认使用简体中文，并包含：

- 实际修改；
- 变更文件；
- 验证命令和结果；
- 存在时的剩余风险或 `unverified` 项。

相关时说明 README 仍是 AI 第一入口、`wuyong-task-wizard` 仍是唯一公开入口，且没有新增未登记的外部源码。
