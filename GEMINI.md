# GEMINI.md

## 读取顺序

Gemini CLI 与 Antigravity 进入本仓库时，按需依次参考：

1. `README.md`：仓库能力面、安装范围与导航入口；
2. `GEMINI.md`：Gemini CLI / Antigravity 宿主调用、子代理、沙箱与工具绑定；
3. `AGENTS.md`：全仓唯一权威共享执行规则事实源（Claude Opus / Claude Code 宿主适配另见 `CLAUDE.md`）。

Antigravity 默认按目录链加载 `AGENTS.md` 与 `GEMINI.md`；Gemini CLI 默认只加载 `GEMINI.md`，需要在 settings 的 `context.fileName` 中加入 `AGENTS.md`（如 `["AGENTS.md", "GEMINI.md"]`）才会读取共享规则。本文件不重复拷贝 `AGENTS.md` 的完整规则正文，只声明 Gemini 宿主专属适配，但下文多代理默认规则在本文件中自足。启动时按当前任务按需读取文件，不得全量扫描全部 `wuyong-*` skill。

## 模型基线

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - claude-opus
  - gemini
  - stronger-successor-models
weak_model_compatibility: best-effort
```

执行合同聚焦权限边界、真实工具调用、可复现证据与 Verification Gate，不为补偿弱模型附加低颗粒认知流程。

## 公开入口与安装范围

`wuyong-task-wizard` 是唯一公开任务执行入口，承担六项固定职责：

1. Instruction Analysis
2. Risk Classification
3. Authorization Boundary
4. Optional Runtime Admission
5. Verification Gate
6. Final Reporting

`wuyong-task-resume` 是唯一公开工程项目恢复别名（只读校验当前工程快照并回到同一 Wizard 生命周期，不替代宿主原生会话恢复）。

Gemini 宿主支持以下等价激活方式：

- 显式命令/提及前缀：`/wuyong-task-wizard <task>`、`@wuyong-task-wizard <task>` 或兼容 `$wuyong-task-wizard <task>`；Antigravity CLI 原生 Skill 调用是消息开头的 `/wuyong-task-wizard`（`/skills` 查看、`/skills reload` 重载），`@` 用于提及文件或子代理会话，`$` 前缀依靠模型按描述自动激活 Skill；
- 工程项目恢复：`/wuyong-task-resume [<task_id>]`、`@wuyong-task-resume [<task_id>]` 或 `$wuyong-task-resume [<task_id>]`；
- 渐进式 Skill 发现：Gemini CLI 从工作区 `.agents/skills`／`.gemini/skills` 与用户目录 `~/.agents/skills`（`--scope user`，与 Codex 共用）／`${GEMINI_CLI_HOME:-~/.gemini}/skills`（`--scope gemini-home`）定位 `SKILL.md`，同层级 `.agents` 优先；Antigravity CLI（1.5.16 起）从工作区 `.agents/skills` 与用户目录 `~/.gemini/config/skills`、`~/.agents/skills` 发现 Skill，同名时 `~/.gemini/config` 优先，不读取 `~/.gemini/skills`，因此 Antigravity 使用 `--scope user`，`--scope gemini-home` 只服务 Gemini CLI。

用户直接描述目标即可，不得展示内部 route 或 Module 选择菜单；退役名称仅由 `wuyong-task-wizard/internal-modules/legacy-invocation-map.json` 无状态归一化。

## 默认执行与多代理绑定（Gemini / Antigravity）

普通只读分析、healthcheck、bugfix、小功能、单模块、文档与测试任务默认采用 Direct Execution：

- 保持 0 次额外确认（每任务上限 10 次用户交互），不创建 task id、Managed snapshot 或第二套会话；
- 写任务先运行 `wuyong-task-wizard/internal-runtime/scope-lock/scope_guard.py create-session` 建立真实工作区基线，收口时按 actual diff 分类审计；
- 每次 Wizard 激活在调用时工作目录的 `codex_context/wizard-sessions` 与 `codex_artifact/wizard-sessions` 保存有界归档（保留最新 3 组，归档失败降级继续已授权任务）。`codex_context/` 与 `codex_artifact/` 作为宿主中立的稳定工程本地运行目录名保持不变。

每次 Wizard 激活中，非 trivial 任务在 initial scope 后至少起 1 个宿主原生子代理；这条规则就是本仓库对子代理的明确要求，不再询问用户。trivial（单文件小改、纯问答）或用户明确要求单 Agent 时保持单 Agent；没有可拆分实现时用只读子代理做影响面、独立验证或 diff 复核。更多子代理只在存在可安全重叠的独立调查、互不冲突写切片或独立验证时增加。两个宿主的工具不同：

| 宿主 | 子代理工具 | 用途与边界 |
| --- | --- | --- |
| Gemini CLI | 子代理以同名工具暴露，如内置只读 `codebase_investigator`；自定义放 `.gemini/agents/` 或 `~/.gemini/agents/` | 需 `experimental.enableAgents`（默认开启）；没有 `invoke_subagent` |
| Antigravity | `invoke_subagent`，类型 `research` | 只读探索源码、架构、地图或外部资料 |
| Antigravity | `invoke_subagent`，类型 `self` | 绑定互不重叠 owned paths 的独立实现切片或独立验证 |
| Antigravity | `invoke_subagent`，类型 `browser` | 需要浏览器的只读核查 |

图像生成不属于多代理 helper：按 `wuyong-image` 使用宿主图像后端（该 Skill 记为 `image-generator`；官方子代理文档未列出此类型，不可用时按 `wuyong-image` 规则返回 `unavailable`），配合 `read_file` 视觉核验后调用 `wuyong-image/scripts/image_runtime.py receive --backend host-imagegen` 校验入库。

多代理硬约束：

- 活跃任务树总 Agent 数 `<= 5`（`Main` 计入，并发 helper/worker 合计最多 4 个）；
- 每次派发绑定唯一 `assignment_id`、互不冲突的写路径所有权、明确验收标准及宿主返回的真实 `conversationId`；
- Worker 严禁执行 `git commit`、`git push`、`git branch`、`wizard_session_store.py` 或直接改写共享地图；
- 宿主子代理配额或通道不可用时，除非用户明确将真实并行设为硬前提，否则自动回退单 Agent 执行，不得用同会话角色扮演冒充子代理证据。

## 沙箱与本地目录约定

macOS Seatbelt 标准沙箱默认允许读写当前工作区与 `/tmp`。执行会创建临时目录的仓库检查套件时，推荐显式设置 `TMPDIR=/tmp`。

原始日志、终端输出、trace、截图、JSON dump 与二进制产物统一写入 `codex_artifact/`；轻量摘要、handoff、manifest 与产物链接写入 `codex_context/`。严禁将 secret、token、cookie、私钥或私有会话材料写入仓库。

## 验证与 Git 红线

Linux、macOS 与普通 POSIX 工作区正式验证入口：

```bash
TMPDIR=/tmp python3 scripts/run_all_checks.py.source --mode quick
TMPDIR=/tmp python3 scripts/run_all_checks.py.source --mode full --format json --summary-only
```

Windows SafeNet 环境受保护正式验证入口：

```powershell
py -3 scripts/run_all_checks_protected.py --mode quick
py -3 scripts/run_all_checks_protected.py --mode full --format json --summary-only
```

`scripts/run_all_checks.py` 仅是内部 SafeNet 受保护执行镜像，不是对外正式命令。

Git 强约束：

- 默认不 `commit`、不 `push`；用户点名动作只授权所点名的范围；
- 没有用户当前消息中的显式创建新分支命令，绝对不允许创建新分支；
- 本仓库提交必须位于 `main`；`force push` 与 PR 创建分别要求当前用户明确授权；
- 不得覆盖或清理用户已有 Dirty Patch。

最终答复默认使用简体中文，如实报告实际变更文件、运行的验证命令与结果、地图影响及剩余风险；未运行验证项必须明确标记 `unverified`。
