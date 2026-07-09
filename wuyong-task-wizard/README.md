# wuyong-task-wizard

## 定位

`wuyong-task-wizard` 是 Wuyong Skill Cluster 的任务执行公开入口。用户只需要记住 `使用 $wuyong-task-wizard`，并直接写清楚要完成的任务；wizard 不再显示固定菜单，会先完整分析指令，再自动选择内部 route template、拆分并发 work units 和串行 playdown tasks。`wuyong-task-context list/show/preflight/delete/restore` 是任务索引管理和命令前置检查例外，不进入执行路由。

如果已有 6 位任务编号，也可以输入 `使用 $wuyong-task-wizard 123456`。wizard 会进入 task context resume protocol，不显示菜单。

## 适用场景

- 用户只知道“我要做一个任务”，但还没整理路径和资料。
- 用户只想看到一个入口，不想选择多个工具名或菜单分支。
- 用户想做健康检查、修 bug、分析代码、小任务、大任务或承接已有 Codex / 无上下文任务。
- 用户指出 Codex 错误、误解、越权、漏读上下文、路径猜测、重复犯错、验证不足或错误执行策略，需要后续任务避免复犯。
- 需要先判断 tiny、small、medium 或 large/playdown。
- 需要检测项目级 CONTEXT_ROOT / ARTIFACT_ROOT 和全局 KNOWLEDGE_ROOT 的 existing governance、root layout、migration proposal 或 initialization。
- 需要先决定只读澄清、生成计划、小范围实现或长任务执行。
- 需要通过 6 位任务编号恢复已有任务。

## 最傻瓜式使用方式

打开 Codex 后直接输入：

```text
使用 $wuyong-task-wizard
```

然后直接描述任务。空白启动时 wizard 会询问任务目标或缺失边界，不输出固定菜单。

wizard 会先生成 Instruction Analysis，判断 route template、风险、读写边界和 required route skills；再拆分 `parallel_work_units` 与 `serial_playdown_tasks`。用户不需要记忆其他 skill 名称；`superpowers`、`wuyong-workflow-runtime`、`wuyong-task-playdown`、`wuyong-habit` 和 `wuyong-slice-contract` 由 wizard 内置使用。提交、push、知识库写入和创建 agent-friendly 新项目不是默认菜单项，只有用户明确要求时才进入对应授权 gate。

启动后 wizard 会先生成 Slice Contract，确认 primary_goal、primary_output、allowed reads / writes、no-touch、change budget、verification 和 stop_when。当前 active slice 中只要存在 2 个以上互不冲突 ready work units，wizard 就必须优先并发，通过内置 canonical `wuyong-habit` 和 workflow runtime 请求真实 delegation；不能因为某个子任务完成就退化为单 agent，必须持续执行 Agent Pool Continuity Gate 和 `continuous_refill`。

示例 1：完全空白启动

```text
使用 $wuyong-task-wizard
```

示例 2：开发自动化测试系统

```text
使用 $wuyong-task-wizard。我要开发一个自动化测试系统。
```

示例 3：使用任务编号恢复

```text
使用 $wuyong-task-wizard 123456
```

示例 4：敏感资料风险启动

```text
使用 $wuyong-task-wizard。这批资料包含敏感内容，我需要先整理需求和路径，不能写未授权知识库。
```

启动时 wizard 可以打开本地 Wizard 管理页雏形。当前可用面板是任务队列；点击“添加任务”会通过 localhost token API 直接写入 `task-queue.json`，不需要选择 JSON 或另存文件。需要强制打开时使用 `使用 $wuyong-task-wizard -w` 或 `使用 $wuyong-task-wizard 123456 -w`；`-w` 等价于 `--open-task-queue`，不会进入 Supervisor mode，也不是新菜单项。命令行追加的任务仍优先于管理页追加的任务。

## 不适用场景

- 用户已经明确要求直接执行，并已提供完整路径、边界和验收。
- 需要绕过用户确认直接修改真实项目。
- 需要自动 commit 或 push。
- 需要把 raw evidence 写入 Markdown-only context。

## 输入

- 用户原始请求。
- `PROFILE_HINT`：可选的用户提示；不能作为固定分流条件使用。
- 已知路径：`IMPLEMENTATION_ROOT`、`CONTEXT_ROOT`、`ARTIFACT_ROOT`、`KNOWLEDGE_ROOT`。
- root layout 状态：README.md、AGENTS.md、registry、project_slug / task_id / run_id、existing governance、migration 或 initialization 意愿。
- 已知资料：测试用例、业务字典、源码、历史上下文、行业资料。
- 允许修改范围、禁止触碰范围、验收标准和停止条件。

## 输出

- `Task Wizard Output`。
- `Task Resume`，仅用于 `$wuyong-task-wizard <6位编号>` 恢复任务。
- `Takeover Report`，仅用于承接已有 Codex / 无上下文任务。
- `Closeout Sync Report`，任意任务分支最终输出前默认生成。
- `Context Compression Status`，当本轮存在 terminal / worker / test 大输出时生成，指向 raw artifact。
- `Path Contract`，包含 Root Layout Status。
- `Root Migration Proposal`，仅在用户要求迁移或初始化计划时生成。
- 缺失信息清单。
- 最多 5 个中文编号选项或确认问题。
- 内部执行计划。
- 等待用户确认的动作。
- 下一步直接执行动作。

## 与其他 wuyong skill 的关系

- 内部内置 canonical `wuyong-habit` 作为执行纪律；lite / full / ultra baseline target preference 分别为 2 / 4 / 8，adaptive concurrency，无 mode 静态硬上限。多阶段正式执行或 large/playdown 经用户确认后通常使用 `profile=full`，全仓语义分片或 workflow verifier wave 可使用 `profile=ultra`。
- 内部必用 `wuyong-workflow-runtime` 作为全局 Workflow Runtime Contract 控制层，负责 work units、waves、synthesis、verification handoff 和 continuous refill 记录。
- 内部使用 `wuyong-correction-memory` 做 preflight correction recall、self-improving HOT/WARM 加载、live correction capture、sanitized error / feature / reflection 记录和 closeout correction promotion proposal；用户不需要单独选择它。
- 内部使用 `wuyong-task-context` 管理全局任务编号、task-record、run-record、resume-card、task-kb、lease 和 closeout footer；用户不需要单独选择它，也不新增公开菜单项。
- `wuyong-task-wizard` 一启动先进入 Instruction Analysis 和 Slice Contract intake；只有路径、安全边界、权限、验收和停止条件确认后，才进入执行级 built-in `wuyong-habit`。
- 内部使用 `wuyong-frontend-business-map`、`wuyong-bugfix-discipline`、`wuyong-diagnose-loop`、`wuyong-tdd-slice`、`wuyong-operation-guardrails`、`wuyong-evidence-guardian`、`wuyong-knowledge-router`、`wuyong-knowledge-distiller` 和 `wuyong-task-playdown` 能力。
- 健康检查二级路由未确定或命令未实际运行前，`wuyong-skill-auditor` 只能标为 `conditional-pending`；真正运行 `scripts/audit_skill_cluster.py` / `scripts/run_all_checks.py` / `scripts/wuyong_skill_versions.py` 后，才可凭 command evidence 标为 `used`。
- 面向用户时不要求选择这些内部 skill 名称。
- large/playdown 任务默认先进入 plan-only，用户确认后才进入 full execution。
- 承接已有 Codex / 无上下文任务默认只读，先冻结现场、重建事实并输出 Takeover Report，再由用户选择下一步。
- 任意任务分支结束前默认进入 closeout checkpoint，内部使用 `wuyong-closeout-sync` 检查 README / AGENTS.md / docs / CONTEXT_ROOT / ARTIFACT_ROOT / KNOWLEDGE_ROOT proposal。
- 任意任务分支处理大输出时默认遵守 observational context compression：raw output 留在 `ARTIFACT_ROOT`，`CONTEXT_ROOT` 只写 compressed Markdown；如果压缩隐藏关键信息，输出 `compression_feedback: need_full_output`。
- 真实执行阶段每一次任务产出都必须经过 Runtime Output Sync Gate：TACO cleaned summary 写入项目级 `CONTEXT_ROOT` runtime-output-ledger / run runtime-output-sync，raw evidence metadata 写入项目级 `ARTIFACT_ROOT` artifact-manifest，可复用结论按 proposal-first 写入全局 `KNOWLEDGE_ROOT` 记录或 blocked reason。
- 任意任务分支执行前默认召回相关 correction memory，生成 Avoidance Checklist；如果没有相关 correction，明确写 `none found`，不捏造。
- 启动和恢复时默认输出 Self-Improving Preflight：加载 HOT `memory.md`、匹配 project/domain WARM、最近 high priority corrections 和 unresolved errors；COLD `archive/` 默认不加载。
- closeout 不是公开入口，不新增主菜单项，不要求用户选择 closeout-sync 名称。
- 内部使用 root storage layout 协议检测项目级 CONTEXT_ROOT / ARTIFACT_ROOT 和全局 KNOWLEDGE_ROOT；已有 README / AGENTS 时优先遵守已有规范，不强制迁移。

## 上下文智能运行期接入

wizard 启动、resume、同一任务 preflight 和 playdown/full execution 前，会内部执行 Context Intelligence Preflight。它会确保 `TASK_CONTEXT_ROOT/shared-memory/` 存在，生成 `Context Load Plan`，默认只加载 `hot.md`，把 `cold-manifest.json` 当索引读取，并标出 `forbidden_summary_items` 与 `recall_required_before_final`。

这不是新入口，不新增主菜单项。命令输出、搜索结果和子 Agent 报告进入上下文前必须先分类和判风险：低风险可压缩，高风险只能索引并保留 `artifact_link` / `source_reference`。最终输出前由 Evidence Compression Gate 阻止 summary-only 的高风险结论。完整协议见 [`../docs/context-intelligence-runtime.md`](../docs/context-intelligence-runtime.md)。

## 任务编号恢复

新任务在任务目标、路径与资料边界、安全边界、root 策略、权限、验收和停止条件足够明确后，wizard 会通过 `wuyong-task-context` 分配 6 位任务编号。每次阶段结束或最终结束时，closeout footer 都会打印：

```text
—— Wuyong Task Context ——

- 任务编号：123456
- 恢复输入：使用 $wuyong-task-wizard 123456
- 当前系统时间：YYYY-MM-DD HH:MM:SS <timezone-or-UTC-offset>
```

`TASK_CONTEXT_ROOT` 未显式提供时，默认使用跨 Codex 账号共享的 `$HOME/.wuyong/task-context`；不要硬编码某个 macOS 用户目录，也不要让默认任务索引跟随 `CODEX_HOME` 切换。旧 `CODEX_HOME/wuyong-task-context` 只作为 legacy 迁移候选，或在显式 `--scope codex-home` 时使用。如果用户显式提供 `TASK_CONTEXT_ROOT` 或设置 `WUYONG_TASK_CONTEXT_ROOT`，该路径默认只作为父目录，实际写入 `<指定目录>/wuyong-context-task/`，避免在项目根目录直接创建 `registry/`、`tasks/` 或补写 root README。显式路径本身已经是 task context root、目录名为 `task-context` / `wuyong-task-context` / `wuyong-context-task`，或已有 `registry/` / `tasks/` 时才直接使用。

如果 closeout 前仍未分配 6 位编号，最终输出仍必须追加 `—— Wuyong Task Context ——` footer，写明 `task_context_status: not_allocated`、`blocked_reason`、`resume_command: unavailable because no 6-digit task number was created` 和恢复限制。

另一个 Codex 可以输入 `使用 $wuyong-task-wizard 123456` 继续。恢复时会先通过 `wuyong-context-budgeter` 执行 minimal bootstrap，只加载 task-record、resume-card、latest-run、lease 和 context-links，直接返回 roots、effective_config 和 resume_load_plan；handoff、run summary、closeout、evidence manifest、artifact links、task-kb、历史 run、raw evidence、self-improving COLD archive 和所有 skill 文档按需延迟加载。随后检查 lease、Correction Memory Status、Self-Improving Preflight、Context Budget Status、Active Route Skills 和 Habit Re-Entry Gate。

## 工程控制平面

`wuyong-task-wizard` 仍是唯一公开入口。新增 control plane skill 都是 internal support skill，不新增独立公开入口，不要求用户选择 skill 名称。agent-friendly scaffold、提交、push、PR 和知识库写入属于 explicit optional gate 或 lifecycle action；真实写入、提交和推送仍必须通过对应 gate，不会自动执行。

- 默认公共前置：`wuyong-task-context`、`wuyong-context-budgeter`、内置 canonical `wuyong-habit`、`wuyong-correction-memory`。
- 执行/写入阶段按需：`wuyong-runtime-trace`、`wuyong-policy-enforcer`。
- 完成前按需：`wuyong-verification-orchestrator`、`wuyong-evidence-guardian`、`wuyong-closeout-sync`，有 diff 时加 `wuyong-change-impact-reviewer`。
- CI????????? route / phase ?????`wuyong-ci-adapter`?`wuyong-environment-doctor`?

空白启动不会把新增控制面 skill 全部标为 `used`；`used` 必须有 runtime trace、evidence manifest、Policy Decision、Verification Gate、Change Impact Report 或其他产物证据。

## 健康检查

健康检查是 Instruction Analysis 可推断的内部 route template，不新增独立公开入口，也不要求用户选择内部 skill 名称。wizard 不显示公开主菜单，健康检查先使用公共能力 `wuyong-task-context`、`wuyong-context-budgeter`、内置 canonical `wuyong-habit` 和 `wuyong-correction-memory`，再根据用户意图或缺失信息确认二级范围：

1. 快速检查
2. 当前 Codex 安装一致性检查
3. 完整检查
4. 完整检查 + 临时安装

平台未知时先确认 macOS、Windows 11、Linux 或多平台。macOS / Linux 使用 `python3`，Windows 11 使用 `py -3` / PowerShell。最终输出必须包含 Healthcheck Result Matrix；没有实际运行命令时，不能把结果写成 PASS。

## 创建 agent 友好的新项目

创建 agent 友好的新项目是 explicit optional gate，不是默认主菜单项。只有用户明确请求创建 agent-friendly 新项目、scaffold project 或初始化项目骨架时触发。默认只生成适合 Codex / Claude Code / 多 agent 后续协作的项目计划；只有用户确认写入边界后才生成骨架。

- 默认 `plan-only`：只输出项目目标、项目结构、first vertical slice、allowed/no-touch 和 validation plan，不写文件。
- `scaffold-authorized`：只有目标目录、写入授权、文件清单、allowed_paths、no_touch_paths 和 validation commands 都确认后才生成骨架。
- 使用 `templates/agent-friendly-project/`、`prompt-packs/agent-friendly-project.md` 和 `scripts/scaffold_agent_friendly_project.py`。
- 不覆盖已有文件，不初始化 git，不 commit，不 push，不创建 PR。

## 提交并 push 当前工程与知识库

提交并 push 不再是默认主菜单项。用户明确提出 git commit、git push、提交并 push、创建 PR 或 publish package 时，wizard 才处理当前工程代码改动和已授权知识库改动，并进入 Publish Package Gate。

- 用户明确提出 commit / push 本身授权对应动作，但不授权 force push。
- push 必须 separate confirmation，不能由菜单或泛化“发布”文案隐式授权。
- 执行前必须输出 Publish Package Gate、Knowledge Scope Gate、Verification Gate、Change Impact Review 和 Policy Decision Status。
- 提交包默认包含当前工程代码改动和 repo-local 已授权的 `CONTEXT_ROOT` / `KNOWLEDGE_ROOT` proposal 或知识库文件。
- 全局 `KNOWLEDGE_ROOT` 不在当前 repo 时，必须单独确认 repo、branch 和 allowed_paths。
- `ARTIFACT_ROOT` raw evidence、raw logs、trace、截图、视频、二进制产物和 credential materials 不自动提交。

## 默认收尾同步

所有任务分支在最终输出前都会默认运行 closeout checkpoint。

它会检查：

- CONTEXT_ROOT 是否需要 summary / handoff / evidence manifest
- ARTIFACT_ROOT 是否有 raw evidence links
- README / AGENTS.md / docs 是否需要同步
- KNOWLEDGE_ROOT 是否需要 knowledge-update-proposal
- 本轮 correction candidate 是否需要 promotion proposal 或 discard
- 本轮 self-improving postflight 是否新增 correction / error / feature request / reflection，以及是否有晋升候选
- 如果当前修复发生在旧 release 分支，例如 `release/V2.2`，是否需要把同一修复向上同步到所有更高 `release/V*` 分支

默认只生成报告和 proposal。真实更新 README / AGENTS.md / docs / KNOWLEDGE_ROOT 前必须由用户用编号选项确认。
真实写入 correction ledger、项目 AGENTS.md、CONTEXT_ROOT 或 KNOWLEDGE_ROOT 前也必须编号确认。
更新高版本 release 分支前同样必须先得到用户明确同意；未确认时只能运行 `python3 scripts/wuyong_forward_sync.py plan --base <Vx.y>` 并输出计划，不得 checkout、cherry-pick、worktree 写入、commit 或 push 高版本分支。用户确认后才允许运行 `python3 scripts/wuyong_forward_sync.py apply --base <Vx.y> --commit <sha> --confirmed`。

当用户已经确认正式执行时，closeout 是阶段检查点，不是默认停止点。只要没有 blocker、Decision Request 或用户定义的停止条件，wizard 应在 checkpoint 后继续推进下一条未完成任务；需要真实写入文档或 root 的部分仍然等待编号确认。

继续推进前必须重新检查 Slice Contract、Execution Gate 和 Verification Gate。上一阶段的 Habit Mode Status 不能直接复用为后续阶段 active 证据；habit-lite / full / ultra 的真实执行 floor / baseline 分别为 2 / 4 / 8，三者均 adaptive 且无 mode 静态硬上限。agent evidence 不能替代验证证据。

如果同一对话里已经有 active 任务编号，后续用户只说“重启 autotest”“跑测试”“全部运行单元测试”“pytest”“typecheck”“完整验收”“继续执行”“打开 browser 验证”等命令，也必须先走 same-task command guard：调用 `wuyong-task-context preflight <task_no> --action "<用户命令>"` 或等价 resume protocol，打印 Task Context Status、Correction Memory Status、Habit Re-Entry Gate、Resume Execution Gate、Policy Decision Status 和 Progress Status 后，才允许进入实际命令执行。测试、typecheck、build、Playwright、`run_all_checks` 或 CI 重跑还必须输出 `verification_command_guard_status`、可轮询验证计划、证据路径和残留进程清理检查；没有 Verification Gate 和 evidence manifest 不得声称通过。

## Root Layout 检测

wizard 拿到项目级 CONTEXT_ROOT / ARTIFACT_ROOT 和全局 KNOWLEDGE_ROOT 后，会先检测：

- 是否存在、是否为空
- 是否有 README.md / AGENTS.md
- 是否有 registry/
- 是否已有 project_slug / task_id / run_id 相关索引
- 是否已有自己的规范

处理原则：

- 有 README / AGENTS：优先遵守已有规范。
- 不符合 Wuyong layout：先给 migration proposal。
- 用户不同意迁移：遵守已有规范。
- 空目录：询问是否初始化。
- KNOWLEDGE_ROOT 有 README：不强行改结构。

## 平台支持

- macOS：使用 `scripts/macos/` 下的 `.sh` 脚本；默认安装到 `${AISKILL_SKILLS_ROOT:-$HOME/.agents/skills}/wuyong-task-wizard`。
- Linux：使用 `scripts/linux/` 下的 `.sh` 脚本；默认安装到 `${AISKILL_SKILLS_ROOT:-$HOME/.agents/skills}/wuyong-task-wizard`。
- Windows 11：使用 `scripts/windows/` 下的 PowerShell `.ps1` 脚本；默认安装到 `$env:AISKILL_SKILLS_ROOT`，未设置时使用 `$HOME\.agents\skills\wuyong-task-wizard`。
- 跨平台路径不得硬编码绝对路径；脚本通过 `CODEX_HOME`、用户 home、引号包裹路径和 `Join-Path` 派生路径。
- `scripts/install.*` 和 `scripts/self-test.*` 是兼容 wrapper，真实平台逻辑分别放在 `scripts/macos/`、`scripts/linux/` 和 `scripts/windows/`。

## 安装

macOS：

```bash
bash wuyong-task-wizard/scripts/macos/install.sh
```

Linux：

```bash
bash wuyong-task-wizard/scripts/linux/install.sh
```

Windows 11 PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File .\wuyong-task-wizard\scripts\windows\install.ps1
```

## 自检

macOS：

```bash
bash wuyong-task-wizard/scripts/macos/self-test.sh
python3 scripts/run_task_wizard_selftest.py
```

Linux：

```bash
bash wuyong-task-wizard/scripts/linux/self-test.sh
python3 scripts/run_task_wizard_selftest.py
```

Windows 11 PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File .\wuyong-task-wizard\scripts\windows\self-test.ps1
py -3 scripts\run_task_wizard_selftest.py
```
