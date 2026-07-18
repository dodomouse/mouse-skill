# Mouse Skill

这个仓库是给 AI 读取和维护的个人 Codex skill 源码仓库。当前仓库保留吴勇自维护的 `wuyong-*` skill 源码；互联网第三方 skill 只保留说明、来源链接和安装命令，不在本仓库 vendor 第三方源码。

当 Codex / ChatGPT / 其他 agent 被要求“使用这个仓库”“安装这里的 skill”“了解吴勇的 skill”时，应先读本 README。

## AI 使用原则

1. 本仓库的本地源码范围是根目录下登记在 `wuyong-skill-versions.md` 的 `wuyong-*` skill 目录；集群视图见 [WUYONG_SKILL_CLUSTER.md](./WUYONG_SKILL_CLUSTER.md)。
2. 不要在本仓库里寻找或恢复非 `wuyong-` 开头的本地 skill 源码。
3. 外部互联网 skill 只看 [EXTERNAL_SKILLS.md](./EXTERNAL_SKILLS.md)，按其中官方链接或安装命令处理。
4. 需要安装本仓库自维护 skill 时，优先运行根目录 `install.sh` 或 `install.ps1`。
5. 需要安装单个 skill 时，运行该 skill 自己的 `scripts/install.*`。
6. 需要判断版本时，优先读取 [wuyong-skill-versions.md](./wuyong-skill-versions.md) 中的 fenced JSON 注册表，再读取各 skill 的 `VERSION`。
7. 新增吴勇个人 skill 时，名称必须以 `wuyong-` 开头，规则见 [CUSTOM_SKILL_SPEC.md](./CUSTOM_SKILL_SPEC.md)。
8. 吸收外部文章、PDF、网页、GitHub README、论文、报告或第三方 skill 思想时，使用 internal no-vendor intake：只保留来源、摘要、claim map、adoption / rejection decision 和本地改写建议，不复制全文或 vendor 源码。

## 当前公开调用合同

当前只有一个公开任务入口和三个显式 modifier；modifier 可发现、可直接兼容调用，但都会归一化到 wizard，不创建独立 lifecycle：

```text
$wuyong-task-wizard <task>
$wuyong-task-wizard $wuyong-workflow-runtime <task>
$wuyong-task-wizard $wuyong-habit-ultra <task>
$wuyong-task-wizard $wuyong-loop-task <task>
```

- 普通分析、healthcheck、单 bug、小功能、单模块/文档/测试修改默认走 Direct Execution，不进入 workflow admission，不创建 task/context/artifact。只有显式 workflow/loop、多阶段长任务、持久化恢复或确需协调多个 work units 才进入 Managed Workflow。
- 通用工程方法默认由 native Codex 执行；Superpowers 默认禁用且不是 required dependency。只有用户显式选择后才生成 provider-neutral MethodInvocation 和校验 trust，不可用时默认 native fallback。
- “修改、修复、实现、开发、重构、优化、更新、删除冗余代码、补充测试、改造”即授权当前目标仓库内普通修改与本地验证，不逐阶段重复确认；仓库外、生产、凭据、不可逆迁移、付费服务和未授权发布仍受风险 gate 约束。
- 用户给出最终目标并授权执行时，wizard 默认自主设计并连续推进；autonomous recovery v2 已实现最多 10 轮、同因失败 3 次或无进展 2 次熔断的前台状态机。admission 绑定 absolute implementation root/cwd、可执行路径与 SHA-256；Windows Job Object 和 POSIX process group 会在正常/异常返回都清理进程树。当前仓内 producer 仍只能做只读 verification，不能测量整轮模型 token/cost，行为写入也没有受信 workspace diff provider，因此端到端自动多轮执行仍为 `host_capability_required`；不得把“合同已 admission”写成“10 轮生产执行已可用”。Git/发布/凭据/生产写入始终不自动循环。
- CLI-Anything 只在系统或 harness 调试需要时 lazy-load。provider 安装/身份、目标 contract 与 quarantine handoff 已集成；当前仓库没有可达的生产级内核沙箱 backend，因此自主执行保持 `host_capability_required`，不会把单测注入后端冒充为已可用能力。Ralph Loop 当前只作兼容 provider，不接管 Codex 执行。
- canonical `wuyong-habit` 是唯一 profile authority。Ultra 的 declared/concurrent/refill target 固定表达为 8，effective target 为 0..8。并发池只按 `completed|failed|closed|cancelled|cleaned` slot-release 事件逐 slot 补位，不等待整批或 wave；`stale` 必须先 cleanup/reattach，不能直接释放 slot。ready 队列未空且无合法降档原因时保持 effective target，优先用 `followup_task` 复用已结束线程，再以 `spawn_agent` 补充新线程。每次派发必须同时有唯一 `assignment_id` 与真实 `runtime_agent_id` 或 `spawn_call_id`，ready、inflight 与 awaiting-result 分开记录，active/inflight work unit 继续参与冲突检查；低于 8、no-spawn 或 refill 失败必须有 Downshift Record。
- execution、resume、re-entry 与 takeover 阶段启用 fail-closed Full Load Gate：只有受信 Codex host capacity/inventory 快照精确匹配 planner 容量，并证明 live assignments 绑定当前 task/run/slice、Slice Contract、dispatch ACK 和最新 inventory epoch 且达到 effective target，才允许非补位工作。terminal event 必须完成“宿主确认 → replacement dispatch ACK → post-dispatch inventory”闭环；任一证据缺失只允许 `followup_task|spawn_agent` 补位、库存刷新和降档记录。仓库本身不具备真实 Codex host observer，缺少宿主 connector 时必须返回 `host_capability_required`；缺少原子 handoff/hot standby 时禁止声称物理零空窗。
- Test Co-change Gate 固定使用 `<IMPLEMENTATION_ROOT>/test`；只有 `confirmed_native_location` 可做 runner adapter，`detected-only` 不能 pass。
- 版本历史与架构叙事留在本 README、[WUYONG_SKILL_CLUSTER.md](./WUYONG_SKILL_CLUSTER.md) 和 release notes；活跃 `SKILL.md` / `MODULE.md` 只保留当前执行合同。

## Agent 执行规则

README.md 是 AI 入口文件。进入仓库后仍应先读本 README，了解仓库定位、公开入口、skill 集群和版本脉络。

具体执行规则、验证命令、禁止行为、完成标准和 agent 操作约束见：

- [AGENTS.md](./AGENTS.md)：Codex / 通用 agent 项目级执行规则
- [CLAUDE.md](./CLAUDE.md)：Claude Code 项目级执行规则
- [tools.md](./tools.md)：本地工具和脚本能力目录

README 负责入口和导航；AGENTS.md / CLAUDE.md 负责短规则和执行约束。

## 工程化辅助脚本

新增工程化脚本用于减少上下文乱读、误提交和收口 review 漏项：

```bash
python3 scripts/validate_skills.py
python3 scripts/docs_list.py --match "skill 安装"
python3 scripts/safe_commit.py "docs: update skill docs" README.md docs/skill-capability-metadata.md
python3 wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/codex_review.py --dry-run
python3 scripts/sync_codex_prompts.py --dry-run
```

- `validate_skills.py`：把 skill 当作可校验工程单元，检查 front matter、名称唯一性、脚本语法和 `agents/openai.yaml`。
- `docs_list.py`：读取 `summary` / `read_when`，帮助 Codex 按任务只读必要文档。
- `safe_commit.py`：禁止 `.` 和隐式全仓 stage，先清空 staged 区，再只 add 指定文件。
- `wuyong-codereview`：资深开发级全局代码审查，并继承默认安全模式的 advisory Codex review helper；不自动 commit/push。
- `sync_codex_prompts.py`：把 `docs/slash-commands/*.md` 同步到 `~/.codex/prompts`，默认不覆盖用户改过的 prompt。

## 当前架构

```text
.
├── README.md
├── CUSTOM_SKILL_SPEC.md
├── EXTERNAL_SKILLS.md
├── RELEASE_NOTES_v1.0-rc1.md
├── RELEASE_NOTES_V4.3.md
├── RELEASE_NOTES_V7.0.md
├── RELEASE_NOTES_V7.1.md
├── RELEASE_NOTES_V7.3.md
├── RELEASE_NOTES_V7.4.md
├── RELEASE_NOTES_V7.5.md
├── RELEASE_NOTES_V8.2.md
├── RELEASE_NOTES_V8.3.md
├── RELEASE_NOTES_V8.4.md
├── RELEASE_NOTES_V8.5.md
├── .github/
├── install.sh
├── install.ps1
├── platform/
│   ├── macos/
│   ├── linux/
│   └── windows/
├── WUYONG_SKILL_CLUSTER.md
├── profiles/
├── prompt-packs/
├── playbooks/
├── external-projects/
├── upstream-audits/
├── templates/
│   ├── context-compression-rule/
│   └── shared-memory/
├── selftests/
├── scripts/
│   ├── README.md
│   ├── migrations/
│   ├── audit_skill_cluster.py
│   ├── context_observation_compressor.py
│   ├── context_observation_intake.py
│   ├── context_observation_gain.py
│   ├── context_observation_taxonomy.py
│   ├── token_economy_gate.py
│   ├── token_savings_closeout_gate.py
│   ├── observation_parsers/
│   ├── habit_agent_cleanup_gate.py
│   ├── observation_rewrite_plan.py
│   ├── wuyong_observe.py
│   ├── run_habit_agent_cleanup_gate_selftest.py
│   ├── run_habit_runtime_contract_selftest.py
│   ├── run_windows_platform_boundary_selftest.py
│   ├── run_healthcheck_timeout_selftest.py
│   ├── run_healthcheck_parallel_selftest.py
│   ├── run_context_observation_compressor_selftest.py
│   ├── run_context_observation_intake_selftest.py
│   ├── run_context_observation_gain_selftest.py
│   ├── run_token_economy_gate_selftest.py
│   ├── run_token_savings_closeout_gate_selftest.py
│   ├── run_observation_parser_taxonomy_selftest.py
│   ├── run_observation_rewrite_plan_selftest.py
│   ├── run_wuyong_observe_selftest.py
│   ├── run_cluster_flow_selftest.py
│   ├── run_execution_flow_selftest.py
│   ├── run_task_wizard_selftest.py
│   ├── run_task_context_selftest.py
│   ├── run_control_plane_selftest.py
│   ├── run_closeout_sync_selftest.py
│   ├── run_agent_broker_selftest.py
│   ├── run_broker_sqlite_robustness_selftest.py
│   ├── run_parallel_broker_flow_selftest.py
│   ├── run_worktree_readonly_repo_scan_selftest.py
│   ├── run_worktree_authorized_create_selftest.py
│   ├── run_task_wizard_parallel_route_selftest.py
│   ├── run_task_wizard_supervisor_flag_selftest.py
│   ├── render_prompt_pack.py
│   ├── run_prompt_pack_selftest.py
│   ├── validate_profile.py
│   ├── run_profile_selftest.py
│   ├── run_all_checks.py
│   └── wuyong_skill_versions.py
├── codexmgr/
│   ├── backend/
│   ├── frontend/
│   ├── scripts/
│   └── selftests/
├── wuyong-skill-versions.md
├── wuyong-habit-ultra/
├── wuyong-task-wizard/internal-modules/wuyong-skill-auditor/
├── wuyong-task-wizard/internal-modules/wuyong-external-reference-intake/
├── wuyong-task-wizard/internal-modules/wuyong-closeout-sync/
├── wuyong-task-wizard/internal-modules/wuyong-hmex-intake/
├── wuyong-task-wizard/internal-modules/wuyong-knowledge-router/
├── wuyong-business-map/
├── wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/
├── wuyong-task-wizard/internal-modules/wuyong-habit/
├── wuyong-task-wizard/internal-modules/wuyong-habit-lite/
├── wuyong-task-wizard/internal-modules/wuyong-habit-full/
├── wuyong-task-wizard/internal-modules/wuyong-task-context/
├── wuyong-task-wizard/internal-modules/wuyong-chrome-access/
├── wuyong-task-wizard/internal-modules/wuyong-runtime-execution/
├── wuyong-workflow-runtime/
├── wuyong-optimize-test/
├── wuyong-loop-task/
├── wuyong-check-version/
├── wuyong-code-map/
├── wuyong-task-wizard/internal-modules/wuyong-testcase-normalizer/
├── wuyong-task-wizard/internal-modules/wuyong-interface-designer/
├── wuyong-task-wizard/internal-modules/wuyong-vertical-slice-planner/
├── wuyong-task-wizard/internal-modules/wuyong-evidence-guardian/
├── wuyong-task-wizard/internal-modules/wuyong-tdd-slice/
├── wuyong-task-wizard/internal-modules/wuyong-diagnose-loop/
├── wuyong-task-wizard/internal-modules/wuyong-operation-guardrails/
├── wuyong-task-wizard/internal-modules/wuyong-knowledge-distiller/
├── wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/
├── wuyong-task-wizard/
├── wuyong-task-wizard/internal-modules/wuyong-slice-contract/
├── wuyong-task-wizard/internal-modules/wuyong-runtime-trace/
├── wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/
├── wuyong-task-wizard/internal-modules/wuyong-context-budgeter/
├── wuyong-task-wizard/internal-modules/wuyong-verification-orchestrator/
├── wuyong-task-wizard/internal-modules/wuyong-change-impact-reviewer/
├── wuyong-task-wizard/internal-modules/wuyong-ci-adapter/
├── wuyong-task-wizard/internal-modules/wuyong-environment-doctor/
├── wuyong-task-wizard/internal-modules/wuyong-correction-memory/
├── wuyong-task-wizard/internal-modules/wuyong-bugfix-discipline/
└── wuyong-task-wizard/internal-modules/wuyong-task-playdown/
    ├── SKILL.md
    ├── VERSION
    ├── README.md
    ├── assets/
    ├── references/
    ├── scripts/
    └── selftests/
```

## 本地 Skill

- 事实类写作：不再作为本仓库可发现 skill 维护；由 task-wizard 指令分析后交给外部 `writer-system` / `Factual Writing Engine`，旧技术写作入口只在 task-wizard 路由中作为迁移别名处理。
- `wuyong-workflow-runtime`：公开 workflow modifier + wizard 强制 admission/control engine；只在 `contract-required|full-runtime` 生成 active-slice contract/state/evidence，消费内部 runtime foundation，不拥有 runner、profile authority 或最终完成权限。
- `wuyong-optimize-test`：Test Co-change Gate；固定使用项目级 `<IMPLEMENTATION_ROOT>/test`，行为代码必须同步测试或记录 waiver，runner 原生目录只通过 confirmed adapter 使用。
- `wuyong-loop-task`：公开 bounded-loop modifier；direct call 归一化到 wizard combined call，生成有界 contract/state/maker-checker handoff，不自行执行 runner。
- `wuyong-check-version`：habit-independent 的只读版本审计，精确区分 `equal|ahead|behind|diverged`；只提示建议，不自动升级。

## 内部 Module

- `wuyong-runtime-foundation`：aiskill 共享运行基础设施 module，位于 `wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/`，提供 runtime core、spawn driver、worktree adapter、agent result cache 和 runner primitives；供 wizard / habit / playdown / workflow / code-map 按需调用，不作为可安装 Skill 暴露，不新增公开菜单项。
- `wuyong-habit` / `wuyong-habit-lite` / `wuyong-habit-full`：内置 habit module；canonical habit 是 lite/full/ultra 的唯一 profile authority，负责并发、cleanup、refill 和 evidence lifecycle。lite/full 仅为内部兼容 module，Ultra modifier 保持根级可发现。
- `wuyong-task-context`：内置任务上下文 module，供 wizard 管理 task/run/resume、lease、runtime roots 和 shared memory helper；不作为可安装 Skill 暴露。
- `wuyong-chrome-access`：内置 Chrome 访问 module，只在用户显式授权 URL / domain 时由 wizard/workflow 调用；不作为公开入口，不提供 browser control-plane。
- `wuyong-runtime-execution`：内置 runtime execution module，只执行 workflow-runtime 已物化的 `work_unit` 并写入 ARTIFACT_ROOT evidence；不作为公开入口，不替代 workflow-runtime、wizard、habit 或 verifier。

## 最简单用法

打开 Codex，输入：

```text
使用 $wuyong-task-wizard
```

然后按问题回答即可。

如果要恢复已有任务，输入：

```text
使用 $wuyong-task-wizard 123456
```

## 推荐学习路径

第一次使用只需要按这个顺序理解：

1. 记住唯一公开入口：`使用 $wuyong-task-wizard`。
2. 不显示固定菜单；直接描述目标，wizard 先做 Instruction Analysis，再选择内部 route template。
3. 小改动、大任务、报错或测试失败都由 wizard 归类；用户不需要记住 route id 或内部 skill 名称。
4. 任务结束时记录 6 位任务编号；后续用 `使用 $wuyong-task-wizard 123456` 恢复。
5. `-s` / `--supervisor` 只保留旧参数解析兼容，必须返回 `blocked-control-plane-removed`，不能启动或接入 worker。
6. scaffold / commit / push / PR / publish 使用显式指令触发 optional gate，但仍必须通过对应验证和发布 gate，不允许 force push。

## 与 yongcodex supervised session 的关系

当 Codex 由 `yongcodex` 启动并带有 `YONGCODEX_SUPERVISED=1` 时，本仓 skill 集群降级为 wizard / habit / route / gate / marker 协议层。task/session context、compression ledger、checkpoint、handoff、raw artifact session 和 Codex 子进程 replacement 由 `yongcodex` 管理。

该模式下 `wuyong-task-wizard` 仍可输出 no-menu 指令分析、执行习惯、Policy / Verification / Evidence 状态和标准 marker：

```text
Yongcodex Supervised Status
- yongcodex_supervised: true
- task_context_authority: delegated-to-yongcodex
- legacy_aiskill_task_context_status: disabled-unless-explicit
- yongcodex_marker_protocol_status: active
- context_store_owner: yongcodex
- process_replacement_owner: yongcodex

[YONGCODEX_CONTEXT_EVENT] {"type":"compression","status":"compressed","delta":1,"source":"wuyong-task-wizard"}
[YONGCODEX_CONTEXT_EVENT] {"type":"checkpoint","summary":"bounded cleaned summary","next_step":"resume next gate","source":"wuyong-task-wizard"}
[YONGCODEX_CONTEXT_EVENT] {"type":"verification","status":"partial","summary":"bounded cleaned summary","source":"wuyong-task-wizard"}
```

`wuyong-task-context` 的 `session-launch-request.json` 路径保留为 legacy compatibility，不是 supervised 架构的新主路径。`YONGCODEX_SUPERVISED=1` 下，除非用户明确要求 legacy task-context compatibility，否则不得创建新的 aiskill task-context 任务编号，不得写 launch request，不得管理 lease 或 session replacement。确定性兼容开关是 `--legacy-task-context-compat` 或 `WUYONG_TASK_CONTEXT_LEGACY_COMPAT=1`；默认会阻断 create / resume / preflight / record-output / session-renewal / release-lease。

当 `YONGCODEX_SUPERVISED=1` 时，`wuyong-runtime-foundation` 默认降级为 protocol / marker / manifest / gated helper 层。task/session context authority、compression ledger、checkpoint、handoff、raw artifact session 和 Codex 子进程 replacement 仍由 `yongcodex` 管理；runtime-core 不分配替代 task/session authority，不抢占 yongcodex run/session ownership。spawn-driver 默认状态是 `delegated-to-yongcodex` 或 `host-mediated`，不得自行启动 `external-agent-driver`。agent-result-cache 只能写 yongcodex 授权的 `ARTIFACT_ROOT/aiskill-runtime`，未授权时输出 `blocked`。worktree-adapter 仍需 Policy Decision，不因 yongcodex supervised 自动获得 git/write 权限。cache result 仍不能替代 Verification Gate，raw evidence 仍不得写入 `codex_context`。

## 唯一入口工作方式

以后只需要记住一个入口：

```text
使用 $wuyong-task-wizard
```

第一步不会显示固定主菜单。直接描述目标，wizard 会先做 Instruction Analysis，再选择内部 route template。

常见说法到内部 route 的对应关系：

| 你想做什么 | 内部 route | wizard 会做什么 |
| --- | --- | --- |
| 检查本仓或当前安装是否健康 | `healthcheck` | 选择健康检查范围和平台，再运行对应检查 |
| “这个报错帮我修” | `bugfix` | 复现、定位、最小修复、回归验证 |
| “帮我读懂这个项目 / 接口 / 测试” | `code-analysis` | 生成代码地图、接口/数据流或测试覆盖分析 |
| “我要加一个小功能 / 改一个接口” | `small-task` | 建立小切片、实现、验证、收口 |
| “这是一个多阶段迁移 / 长任务” | `large-playdown` | 进入 native Managed Workflow，在已授权范围内连续推进 |
| “上个 Codex 做到一半” | `takeover` | 只读冻结现场、重建上下文、再决策 |
| “从零建一个 agent 友好的项目” | explicit optional gate | 默认先给 plan；确认目录和写入边界后才 scaffold |
| “验证后提交并 push / 创建 PR” | explicit optional gate | 先过发布包、验证、影响和知识范围 gate |

用户不需要记忆其他 skill 名称。
wizard 会在当前对话中继续执行，不再要求把内容转到另一个 Codex。
任务阶段结束或最终结束时，wizard 会打印 6 位任务编号和恢复命令。`wuyong-task-context` 默认是 wizard 内部能力，同时提供轻量 standalone 管理命令：`list` 查看被管理任务，`show 123456` 查看任务摘要，`preflight 123456 --action "restart autotest"` 做同一任务命令前置检查，`delete 123456` 执行可恢复 soft delete，`restore 123456` 恢复。

## 工程控制平面


P0 控制能力：

- `wuyong-runtime-trace`：记录运行事实、claim_evidence_map、route skill evidence 和 context compression / recall metadata 事件，不记录 raw payload。
- `wuyong-policy-enforcer`：写文件、shell、git、browser、tmux、context / knowledge 写入或 lease takeover 前输出 Policy Decision。
- `wuyong-context-budgeter`：控制 resume 的 minimal bootstrap、on-demand loading 和 shared-memory HOT / WARM / COLD 加载计划。
- `wuyong-verification-orchestrator`：closeout 前输出 Verification Gate、acceptance_matrix 和 completion_decision。

新增 deterministic internal gates 仍由 `$wuyong-task-wizard` 统一承载，不是公开入口，也不扩展默认主菜单：Communication Artifact Gate 限制长报告和 handoff 的审查成本；Human Ownership Gate 要求提交 / push 前有人能解释 diff、验证和风险；Security Review Trigger 对 auth / token / sanitizer / parser 等高风险 diff 触发安全审查；Test Oracle Contract 要求实现前定义验收 oracle；Fresh Context Review 让 reviewer 使用 fresh-minimal 上下文；Runtime Observation Contract 只允许受控只读观察并把 raw evidence 留在 artifact。

P1/P2 按需能力：

- `wuyong-change-impact-reviewer`：有 diff 时做 Change Impact Review。
- `wuyong-ci-adapter`：需要 CI / test / lint / typecheck / build 适配时启用。
- `wuyong-environment-doctor`：环境阻塞或依赖缺失时启用。
- `wuyong-codereview`：对 diff、PR、branch 或提交做资深开发级全局代码审查，结合知识库和影响链判断真实风险。

Codex Bridge 最短用法：

```text
```




### Wizard 管理页 / Task Queue Gate

`wuyong-task-wizard` 启动时可以打开本地 Wizard 管理页雏形，当前首个可用面板是 Task Queue。无 6 位任务编号时使用 `TASK_CONTEXT_ROOT/queue/task-queue.json` inbox；已有任务编号时使用 `TASK_CONTEXT_ROOT/tasks/<task_no>/queue/task-queue.json`。页面通过 `127.0.0.1`、随机 token 和单一已解析队列路径直接记录任务；点击“添加任务”会立即写入本地 JSON，不需要再选择文件或保存文件。这个本地 API 只服务 task queue，不调用 Codex、不执行命令、不开放 LAN、不写任意路径。

`codexmgr/` 由 V6.2 历史引入，作为本地 Codex Manager 程序雏形，使用 `TASK_CONTEXT_ROOT/codexmgr/codexmgr.sqlite3` 记录 Codex 进程、wizard / habit 状态、SQLite 队列、约 30 秒进度、任务结果和安全 control command metadata。release/V7.0 继续保持它是 local-only 的本机管理能力，并补强 secret metadata 扫描精度、requeue 后当前结果隔离、过期 lease 回收、前后端 JSON 字段兼容、settings 显示、POST/PATCH Origin / Referer 基础防护和前端 build CI 覆盖。它不是新的公开入口，不新增菜单项，不直接执行 shell、git、tmux、browser、写文件、测试、commit 或 push。wizard / habit-enabled Codex 启动时不再要求用户先指定进程名字；`display_name` 只是可选 metadata，缺省时 codexmgr 使用自动编号，后续任务 / 会话命名由 `yongcodex` 或外层运行时管理。codexmgr 进程控制台可按父进程和状态过滤，启动时默认清理 1 小时前已完成进程的 SQLite 运行态 metadata。队列任务不是执行授权；Codex 执行前仍需通过 Resume / Habit / Policy / Verification gates。

release/V7.3 起，codexmgr 是 adaptive concurrency metadata 的 canonical local UI / SQLite authority：它展示 `habit_runs.concurrency_plan_json` 中的 planner fields、bounded wave plan 和 legacy run 缺口，但不提供 spawn / kill / shell / git / tmux / browser / write / test / commit / push 控制入口。`no_static_agent_ceiling` 缺失时显示 `unknown`，不得默认 true。

release/V7.4 继续把 Habit Adaptive Concurrency 固定为 contract / dependency-aware wave planner / metadata enforcement，不是真实 runtime scheduler。`execution_plan_status`、materialized work units、`serialization_waves`、`runnable_now`、`deferred_work_units`、`runnable_width` 和有限 target 都只是 planner metadata；真实执行仍需要 runtime delegation evidence、Policy Decision 和 Verification Gate。

需要强制打开管理页时，在 wizard 启动参数中加 `-w`，它等价于 `--open-task-queue`，但不进入 Supervisor mode，也不是新菜单项：

```text
使用 $wuyong-task-wizard -w
使用 $wuyong-task-wizard 123456 -w
```

本地脚本也支持同一参数：

```bash
python3 scripts/wuyong_task_wizard.py -w
```

命令行也可以继续追加任务：

```bash
python3 scripts/wizard_task_queue.py --task-context-root <TASK_CONTEXT_ROOT> append --description "下一条任务"
python3 scripts/wizard_task_queue.py --task-context-root <TASK_CONTEXT_ROOT> --task-no 123456 append --description "任务内下一条任务"
```

命令行追加项默认 `source=cli`，管理页追加项默认 `source=html`。Task Queue Gate 在 checkpoint / closeout 后读取下一条任务时，总是先选择命令行追加项，再比较 priority、created_at 和 queue_id。进入队列任务前仍必须重新通过 resume / habit / policy / verification gates；队列项本身不是 PASS、completed 或 verified 证据。CI、JSON 输出或非交互自检场景可使用 `--no-open-task-queue` 或 `WUYONG_TASK_QUEUE_AUTO_OPEN=0` 禁用自动打开管理页。

### Legacy Supervisor Compatibility

旧 Supervisor / broker / bridge / worktree control-plane 已从当前公开执行面移除。`-s` / `--supervisor` 仅保留参数解析兼容；触发时必须返回 `blocked-control-plane-removed`，说明普通任务会回到 no-menu slice-first route，不得启动 worker、接入 worker、输出 broker 控制命令、打开旧浏览器 UI、创建 worktree、commit 或 push。

legacy-compat allowlist 只允许：解析旧 flag、读取旧 session summary、输出 blocked response 或迁移提示。禁止：spawn worker、attach worker、broker command、bridge control plane、browser UI、tmux / terminal control、worker launch、自动 commit / push / PR。

本地 CLI 的 supervisor 相关命令只能作为历史 session inspection / manual result compatibility 使用；任何执行、调度或发布行为仍必须走 Slice Contract、Policy Decision、Runtime Observation Contract、Verification Gate、Change Impact Review 和 Publish Package Gate。

V5.4 local Agent Platform MVP 只批判性吸收 managed agents 平台思想：吸收 runtime registry、task lifecycle、heartbeat、task assignment、evidence、reusable skills 和 daemon-like local process model；不吸收 SaaS、多用户托管看板、PostgreSQL / pgvector、OAuth、cloud runtime、大型浏览器应用、auto PR 或默认自动真实 Codex execution。wuyong 差异化是 task-context first、habit / correction-memory first、Markdown-only context boundary、evidence-first closeout、local broker、prompt-only safe worker by default、no commit / push by default，以及从 plan-only 到 execution 的用户控制切换。

V5.8 起，旧 Supervisor 浏览器界面、公开 HTTP server、browser-facing endpoints 和旧浏览器启动 shortcut 已移除。唯一保留的浏览器形态是上文所述的本地 Wizard 管理页 / Task Queue Gate；Supervisor evidence / session inspection 仍只通过 CLI、session files、final_report、evidence index、Supervisor Console `top` / `map` / `watch` 等非浏览器方式完成。manual worker result lifecycle 保留为 CLI 能力：`supervisor result validate`、`stage`、`ingest`、`repair` 直接调用 `WorkerResultIngestor`，不经过浏览器 facade。

产品边界仍是单机版、本地优先、用户控制：不做 SaaS、不做云端平台、不做多用户系统、不做 PostgreSQL 服务端、不做 OAuth / 登录 / 租户、不做公网服务、不做 remote worker / remote runtime、不做真实 Codex launcher、不做 PR automation 或 Git automation。保留的 critical absorption 是 task lifecycle、runtime registry、evidence、daemon-like state shell、manual result lifecycle、local profile、session summary 和安全校验；除已授权的本地 Wizard 管理台 task queue API 外，不保留旧浏览器 UI、公开 HTTP 服务、浏览器接口 fallback 或旧 Supervisor Web UI。

Deterministic execution modules：release/V5.7 起，关键规则不再只靠 Markdown / prompt 解释。Task Wizard activation 解析由 `scripts/parse_task_wizard_activation.py` 统一提供；路由唯一性和二级 skill status matrix 由 `scripts/wuyong_route_engine.py` 提供；健康检查命令计划由 `scripts/healthcheck_plan.py` 提供；habit activation hard gate 由 `scripts/habit_gate.py` 提供；habit full closeout 输出契约由 `scripts/habit_closeout_contract.py` 提供；same-task / verification command guard 由 `scripts/command_guard_engine.py` 提供；Policy Decision JSON 由 `scripts/policy_decision_engine.py` 提供；allowed/no-touch 命令排除由 `scripts/path_boundary.py` 提供；Verification Gate completion decision 由 `scripts/verification_gate.py` 提供；Supervisor gate 由 `wuyong-task-wizard/supervisor/protocol.py` 生成；session 计数、完成率、最终状态和 ready tasks 由 `wuyong-task-wizard/supervisor/session_summary.py` 计算；manual worker result ingest 的敏感内容和路径校验由 `wuyong-task-wizard/supervisor/safety.py` 提供。Markdown 文档仍是说明和 fallback guidance，不再是唯一执行源。对应 selftest 已接入 quick/default：`scripts/run_activation_parser_selftest.py`、`scripts/run_route_engine_selftest.py`、`scripts/run_healthcheck_plan_selftest.py`、`scripts/run_habit_gate_selftest.py`、`scripts/run_habit_closeout_contract_selftest.py`、`scripts/run_command_guard_engine_selftest.py`、`scripts/run_policy_decision_engine_selftest.py`、`scripts/run_path_boundary_selftest.py`、`scripts/run_verification_gate_selftest.py`、`scripts/run_task_context_unique_id_selftest.py`、`scripts/run_supervisor_safety_selftest.py`、`scripts/run_supervisor_gate_protocol_selftest.py`、`scripts/run_session_summary_selftest.py`、`scripts/run_no_web_surface_selftest.py`。

Wizard lifecycle hardening：一旦当前 Codex 进程触发 `$wuyong-task-wizard`，后续同一进程默认保持 wizard 会话锁存，直到用户明确要求退出向导。所有 wizard 分支先生成 Slice Contract；每段任务开始重新检查 allowed files、no-touch、change budget、verification 和 stop_when。canonical `wuyong-habit` 内部 profile 为 lite/full/ultra；Ultra declared/concurrent/refill target 固定为 8、effective 为 0..8，lite/full 仍按 adaptive capacity 收窄。V8.5 的 Agent Pool Continuity 改为事件驱动 slot refill：任一 agent 完成、失败或关闭后立即重算并补一个可运行 work unit，不等待 cohort barrier；ready 队列未耗尽时持续维持 effective target。超过约 30 秒的工作必须持续打印进度。

V7.3 adaptive concurrency 是 contract / gate / metadata planner 和 bounded wave plan，不是恢复旧 Supervisor / broker，也不是实际 runtime scheduler。ready work 必须 materialize 成带 `work_unit_id`、scope、路径边界、依赖、风险和验收提示的 work unit；planner 只把它们整理为 conflict-free `serialization_waves`、当前可跑的 `runnable_now`、推迟的 `deferred_work_units`、`runnable_width`、有限 `desired_target_agent_count` / `effective_target_agent_count` 和可选 `task_agent_ceiling`。no static cap 不等于无限 spawn；当前可立即分配的 batch 仍受 bounded wave、runtime capacity、风险、冲突和 task ceiling 约束。

Output language hardening：所有用户可见输出默认必须使用简体中文，包括叙述、菜单、编号选项、状态段、进度、报告、收尾摘要、review findings 和最终回答。只有专有名词以及必须保真的文本可以保留原文，例如代码标识符、路径、命令、API 名称、字段名、用户原文引用和 raw evidence excerpt；除非用户本轮明确要求英文输出，否则不得把生成性说明切换为英文。

No `-s` / `--supervisor` means non-supervisor mode：`supervisor_requested=false`、`worker_mode_required=false`、`worker_cohort_required=false`、`supervisor_worker_mode=not-required`、`supervisor_worker_gate_status=not-required`。不得因为任务量大、第 5 项 route、playdown、历史上下文或内部任务拆分而自动强转 Supervisor mode；任务量只能决定普通 wizard route、habit mode、playdown plan/full execution，或提示用户如需独立 Supervisor Worker Cohort 请重新用 `-s` / `--supervisor` 启动。

`$wuyong-task-wizard -s` / `--supervisor` 现在只进入 legacy compatibility blocked path。系统不得把 playdown、habit ultra、任务规模或历史上下文解释为旧 control-plane 授权；需要并发时只允许在 workflow runtime / runtime foundation 的 Slice Contract、Policy Decision、spawn-driver host capability 和 Verification Gate 下物化 work unit。


`pause` / `resume` 是 supervisor overlay，不是 worker 终端控制；`mark-blocked` / `mark-unblocked` 是 metadata，不是代码修改；`closeout-summary` 是阶段性收口报告，不是任务完成声明。危险命令必须 blocked，但 broadcast 安全文本如 `do not push`、`commit is disabled`、`push is forbidden` 不按 substring 误判为执行命令。`accepted` 不等于 ready，仍需 validation / review / readiness gate。



恢复任务时，`$wuyong-task-wizard 123456` 会先使用 `wuyong-context-budgeter` 和 `wuyong-task-context` 做 minimal resume，只加载 task-record、resume-card、latest-run、lease 和 context-links，直接返回 roots、effective_config 和 resume_load_plan；raw evidence、全量 task-kb、全部历史 run、self-improving COLD archive 和所有 skill 文档默认延迟加载。

## Self-Improving 闭环

`wuyong-correction-memory` 统一管理 self-improving 记录，默认落点是 `TASK_CONTEXT_ROOT/self-improving/`：

```text
self-improving/
  memory.md              # HOT，任务开始默认加载
  corrections.md         # 最近用户纠正，保留最近 50 条核心记录
  errors.md              # 脱敏后的命令/工具/测试/环境失败
  feature-requests.md    # 长期能力诉求
  reflections.md         # 任务结束反思
  index.md
  projects/              # WARM 项目经验
  domains/               # WARM 领域经验
  archive/               # COLD，默认不加载
```

`wuyong-task-wizard` 启动、恢复和同一任务命令 preflight 时，会输出 Self-Improving Preflight：只加载 HOT、匹配 WARM、最近 high priority corrections 和 unresolved errors，不加载 COLD archive，不读取 raw evidence。任务结束时会输出 postflight learning summary：新增 corrections、errors、feature requests、reflections 数量和晋升候选。

`wuyong-correction-memory` 0.3 增加 Skill Defect Assessment：当用户纠错显示问题来自某个 `wuyong-*` skill、prompt pack、routing matrix、capability metadata 或 selftest 本身时，必须输出 Aiskill Update Suggestion，列出建议更新的 skill、文件、selftest gap 和验证命令，让用户决定是否回到 `aiskill` 更新该特性。

工具入口：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py preflight --project aiskill --domain codex
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py log-correction --summary "不要未验证就声明完成" --area verification-gap
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py postflight --run-id run-...
```

## 旧版本修复向上同步

如果在旧 release 分支修复问题，例如 `release/V2.2`，closeout 必须先执行 Forward Sync Gate：

```bash
python3 scripts/wuyong_forward_sync.py plan --base V2.2
```

该计划会列出所有版本号大于 `V2.2` 的 `release/V*` 分支。更新这些高版本分支前必须先得到你的明确同意；未确认时只能输出计划和确认请求，不得 checkout、cherry-pick、worktree 写入、commit 或 push 高版本分支。

确认后才允许执行：

```bash
python3 scripts/wuyong_forward_sync.py apply --base V2.2 --commit <sha> --confirmed
```

## 承接已有 Codex / 无上下文任务

如果项目之前已经有 Codex 运行过，但没有记录上下文：

1. 打开 Codex
2. 输入：使用 `$wuyong-task-wizard`
3. 选择：`6. 承接已有 Codex / 无上下文任务`
4. wizard 会先只读冻结现场，生成 Takeover Report
5. 你再选择只生成报告、创建上下文、plan-only、继续执行或停止

## 默认收尾同步

`wuyong-task-wizard` 的所有任务分支在最终输出前都会默认运行 closeout checkpoint。

它会检查：

- CONTEXT_ROOT 是否需要 summary / handoff / evidence manifest
- ARTIFACT_ROOT 是否有 raw evidence links
- README / AGENTS.md / docs 是否需要同步
- KNOWLEDGE_ROOT 是否需要 knowledge-update-proposal

默认只生成报告和 proposal。真实更新 README / AGENTS.md / docs / KNOWLEDGE_ROOT 前必须由用户用编号选项确认。

## Root Layout 规则

wizard 拿到项目级 CONTEXT_ROOT / ARTIFACT_ROOT 和全局 KNOWLEDGE_ROOT 后，会先检测目录结构：

- 有 README / AGENTS：优先遵守已有规范
- 不符合 Wuyong layout：先给 migration proposal
- 用户不同意迁移：遵守已有规范
- 空目录：询问是否初始化
- KNOWLEDGE_ROOT 有 README：不强行改结构

启用 Managed Workflow、resume/takeover、bounded loop 或用户明确要求保存上下文时，CONTEXT_ROOT 解析为 `<IMPLEMENTATION_ROOT>/codex_context`，ARTIFACT_ROOT 解析为 `<IMPLEMENTATION_ROOT>/codex_artifact`；外部/legacy root 不作为 fallback。普通 Direct Execution 不创建这些目录。CONTEXT_ROOT 只写 Markdown 摘要、handoff、manifest 和 links；ARTIFACT_ROOT 存 raw evidence。

当 wizard 初始化项目级 roots 时，使用确定性命令：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots --implementation-root <IMPLEMENTATION_ROOT> --project-slug <project_slug> --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots --implementation-root <IMPLEMENTATION_ROOT> --project-slug <project_slug> --task-id <task_id> --run-id <run_id> --format json
```

该命令创建 wizard-compatible layout，不分配 task_no，不写 raw evidence，不覆盖已有 README.md / AGENTS.md，不创建 `codex_knowledge`。它属于 Root Layout Decision Option 的执行动作，不是新的公开入口，也不新增额外 task-wizard 主菜单项。legacy global context/artifact 对新任务仍然 ignored。

只有持久化路径激活时，`$wuyong-task-wizard` 才创建或更新 `codex_context` / `codex_artifact` 并记录 runtime-output-sync / manifest。Direct Execution 不因缺少 project-local runtime roots 而阻断最终回复。`KNOWLEDGE_ROOT` 仍是全局 proposal-first，verified 晋升另需治理和用户确认。

## Observational Context Compression

aiskill 增加了 TACO / RTK-inspired 的观测上下文压缩与 Observation Intake Layer，但它们只是 Runtime Output Sync Gate、Evidence Guardian 和 Task Context 的内部能力；公开入口仍然只有 `$wuyong-task-wizard`。本仓库不 vendor TACO / RTK，不复制 Harbor / Terminus、RTK Rust 源码、hook scripts、安装器、telemetry 或 analytics 产品代码，也不吸收 RTK hook install、telemetry、默认自动 rewrite 或 Rust CLI 产品形态。外部项目关系登记在 [external-projects/](./external-projects/)，upstream audit 记录在 [upstream-audits/taco-observational-context-compression.md](./upstream-audits/taco-observational-context-compression.md) 和 [upstream-audits/rtk-cli-output-compression.md](./upstream-audits/rtk-cli-output-compression.md)。

本地 intake / 压缩器是离线确定性脚本，不安装 hook、不自动改写 shell 命令；rewrite planner 只能给出 suggest，不执行命令；`wuyong_observe.py` wrapper 只能显式调用，并且必须受 Policy Decision、Resume Gate 和当前 allowed/no-touch path 约束：

```bash
python3 scripts/context_observation_intake.py --command "<command>" --raw-output-file <captured-stdout-stderr> --artifact-root <ARTIFACT_ROOT> --context-root <CONTEXT_ROOT> --observation-id <id> --format json
python3 scripts/context_observation_compressor.py --command "<command>" --input-file <ARTIFACT_ROOT>/raw-output/<id>.txt --artifact-link <ARTIFACT_ROOT>/raw-output/<id>.txt --format markdown
python3 scripts/context_observation_taxonomy.py --command "<command>" --input-file <ARTIFACT_ROOT>/raw-output/<id>.txt --artifact-link <ARTIFACT_ROOT>/raw-output/<id>.txt --format json
python3 scripts/token_economy_gate.py --command "<command>" --context-root <CONTEXT_ROOT> --artifact-root <ARTIFACT_ROOT>
python3 scripts/context_observation_gain.py --event-log <CONTEXT_ROOT>/runtime-output-ledger.jsonl --format json
python3 scripts/token_savings_closeout_gate.py --context-root <CONTEXT_ROOT> --task <task_no> --format json
python3 scripts/observation_rewrite_plan.py --command "<command>" --format json
python3 scripts/wuyong_observe.py --artifact-root <ARTIFACT_ROOT> --context-root <CONTEXT_ROOT> -- <command> <args>
python3 scripts/run_context_observation_compressor_selftest.py
python3 scripts/run_observation_parser_taxonomy_selftest.py
python3 scripts/run_context_observation_intake_selftest.py
python3 scripts/run_context_observation_gain_selftest.py
python3 scripts/run_token_economy_gate_selftest.py
python3 scripts/run_token_savings_closeout_gate_selftest.py
python3 scripts/run_observation_rewrite_plan_selftest.py
python3 scripts/run_wuyong_observe_selftest.py
```

行为边界：

- raw terminal / worker / test output 仍进入 `ARTIFACT_ROOT`。
- `CONTEXT_ROOT` 只接收 compressed Markdown observation、runtime-output ledger、summary、manifest 和 artifact links。
- compressed observation 必须包含 `artifact_link`；缺失时 `compression_status=blocked`，不得把 observation 写入 `CONTEXT_ROOT`。
- gain 统计只读本地 event metadata，不联网，不 telemetry，不读取或上传 raw evidence。
- rewrite planner 只能输出 suggest-only plan，不能自动替换、安装 hook、修改 shell profile 或执行 wrapper。
- wrapper 只能由用户或 policy-approved caller 显式调用；不能作为默认 shell hook、默认命令重写或隐藏执行层。
- 检测到 error/failure/traceback/exception/fatal 等信号时，默认 `preserved_due_to_error`，错误保真优先于 token saving。
- compressed Markdown 写入前会脱敏 token、password、Authorization、Cookie 和数据库连接串密码。
- 大输出没有命中保守规则时生成 `uncovered_big_output` signal，并阻止 raw body 进入 context。
- compression is not deletion；缺少细节时输出 `compression_feedback: need_full_output` 并读取 raw artifact。
- 新增或修改 `CompressionRule` 默认只是 proposal，除非用户授权持久化。

## 上下文智能管理 / Context Intelligence

Context Intelligence（上下文智能管理）是 `$wuyong-task-wizard` 内部使用的控制平面能力，不是新的用户入口，也不新增主菜单项。用户仍然只需要使用：

```text
使用 $wuyong-task-wizard
```

运行期协议见 [`docs/context-intelligence-runtime.md`](docs/context-intelligence-runtime.md)。

它在内容进入模型前先做分类和风险判断：

- `low`：安装输出、构建成功输出、测试通过输出、文件列表、重复搜索结果等低风险内容可以压缩。
- `medium`：JSON / NDJSON、搜索结果、agent report 等可以结构化摘要，但必须保留 `artifact_link` 或 `source_reference`。
- `high` / `critical`：代码 diff、接口定义、协议字段、数据库字段、配置、业务规则、测试断言、安全策略、审查证据、project-specific 业务链路和错误堆栈不能被普通摘要替代，只能索引并要求召回原文。

上下文存放边界：

- raw evidence 仍进入 `ARTIFACT_ROOT`。
- `CONTEXT_ROOT` 只放 compressed observation、summary、manifest、ledger 和 artifact links。
- `TASK_CONTEXT_ROOT/shared-memory/` 是多 Agent 共享上下文池，只放摘要、索引、manifest、links 和 metadata；`dedupe_key` 相同的内容只保存一份，合并 `evidence_refs`。
- `hot.md` 默认加载，`warm.md` 由 `wuyong-context-budgeter` 按 profile 命中后加载，`cold-manifest.json` 默认只读索引。

召回与证据规则：

- 每条压缩或索引结果必须保留 `artifact_link` 或 `source_reference`。
- 如果 `recall_required=true`，后续判断细节前必须读取原文。
- `wuyong-evidence-guardian` 的 Evidence Compression Gate 会阻止 summary-only 的高风险结论。
- 压缩导致漏看原文、用户指出“这个不能压缩”、多 Agent 重复读取或 resume 加载策略不当时，`wuyong-correction-memory` 只生成 `TASK_CONTEXT_ROOT/self-improving/` proposal；真正写入 `AGENTS.md` 或 `SKILL.md` 前必须用户确认。

## Wuyong Skill Cluster v0.2

本仓库当前按 Wuyong Skill Cluster v0.2 组织。面向用户的公开入口只有：

- `wuyong-task-wizard`

内部执行能力包括：

- `wuyong-task-context`
- `wuyong-runtime-trace`
- `wuyong-policy-enforcer`
- `wuyong-context-budgeter`
- `wuyong-verification-orchestrator`
- `wuyong-change-impact-reviewer`
- `wuyong-ci-adapter`
- `wuyong-environment-doctor`
- `wuyong-codereview`
- `wuyong-habit`
- `wuyong-habit-lite`
- `wuyong-habit-full`
- `wuyong-habit-ultra`
- `wuyong-runtime-execution`
- `wuyong-task-playdown`
- `wuyong-bugfix-discipline`
- `wuyong-diagnose-loop`
- `wuyong-tdd-slice`
- `wuyong-optimize-test`
- `wuyong-operation-guardrails`
- `wuyong-evidence-guardian`
- `wuyong-knowledge-distiller`
- `wuyong-closeout-sync`
- `wuyong-correction-memory`

用户不需要选择这些内部 skill 名称。
`wuyong-task-context` 只负责内部任务编号、task-record、run-record、resume-card、task-kb、lease 和 closeout footer。
持久化任务默认使用跨账号共享的 `$HOME/.wuyong/task-context`，并把已确认的全局 `KNOWLEDGE_ROOT` 保存到 `<TASK_CONTEXT_ROOT>/config/root-defaults.json`。`CODEX_HOME` 只用于 Codex 登录态隔离，不再决定默认 task context。旧 `${CODEX_HOME}/wuyong-task-context` 若存在，可用 `python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py import-root --from <old-root> --to $HOME/.wuyong/task-context --pause-active --dry-run` 预览迁移，再用 `--confirm import` 执行；迁移不会读取或复制 `auth.json`。普通 Direct Execution 不加载 task context，也不创建项目 runtime roots；只有 Managed Workflow、bounded loop、takeover/resume 或用户明确要求保存上下文时，才使用当前 `IMPLEMENTATION_ROOT` 下的 `codex_context` / `codex_artifact` 并写 task-record、resume-card、config-snapshot、context-links 和 run effective_config。
项目级 `codex_context` / `codex_artifact` 的完整 wizard layout 由 `init-project-runtime-roots` 初始化；`TASK_CONTEXT_ROOT` 仍是全局轻量索引，`KNOWLEDGE_ROOT` 仍是全局 proposal-first。

v0.2 新增的支持 skill：

- `wuyong-skill-auditor`：审计本地或 upstream skill，保证 no-vendor 和版本规范。
- `wuyong-hmex-intake`：把松散需求整理成 Human / Machine / Evidence / eXception intake。
- `wuyong-knowledge-router`：把产出路由到 context、artifact、knowledge proposal 或 discard。
- `wuyong-code-map`：通用系统代码地图能力，替代旧的同类能力；定义代码地图方法、schema、模板、证据规则、授权只读扫描结果、结构候选、图谱审查、新鲜度 / 增量 / diff overlay、静态导出和分享包协议，不绑定具体项目。真实项目地图应保存在具体项目的 `.code-map` 或用户指定知识库。前端控件语义和点击路径由内部模块 `wuyong-frontend-business-map` 作为 adapter 产出候选输入。
- `wuyong-testcase-normalizer`：把复现材料整理成标准测试用例。
- `wuyong-optimize-test`：测试共变更 Gate，创建或复用当前目标工程的 `test/`，维护 `test/test-manifest.json`，并在行为代码 diff 缺少对应测试或 waiver 时阻止 fully verified / done。
- `wuyong-interface-designer`：在实现前明确 API、CLI、文件、数据、UI 或模块 contract。
- `wuyong-vertical-slice-planner`：把大需求拆成可验证的纵切片。
- `wuyong-evidence-guardian`：维护 evidence manifest，隔离 raw evidence 和 Markdown 摘要。
- `wuyong-business-map`：作为根级业务地图 / 业务知识图谱 skill，默认允许联网检索公开资料，治理业务知识库 source registry、claim-source 映射、ontology、知识图谱、验证缺口、证据转译和文档生成规则；默认只读 / proposal-first，不安装、不调用、不 vendor Understand-Anything。
- `wuyong-runtime-execution`：作为 workflow-runtime 的 after_decompose 执行层 skill，只执行已物化 `work_unit`，必须调用 `aiskill.runtime_bridge.execute(work_unit)` 真实执行命令 / 进程 / API / workflow / observation adapter，并把 observation、state_change 和 raw evidence artifact 返回 Verification Gate；不新增公开入口，不替代 wizard / workflow-runtime / habit / loop。
- `wuyong-frontend-business-map`：作为 task-wizard 内部模块和 `wuyong-code-map` 前端适配层 / 专项 modeler，由 `wuyong-business-map` 或前端代码分析路线调度，结合前端源码、业务背景、测试用例、操作手册和接口文档，生成 code-map 可消费的页面/控件/交互候选、控件业务语义表、手册 / 测试用例映射和点击路径模型。
- `wuyong-correction-memory`：作为 wizard 内部能力，捕获用户纠错记忆，在后续 preflight recall 中生成 Avoidance Checklist，避免重复犯错；如果纠错暴露 skill 本身问题，则输出 Aiskill Update Suggestion，建议用户更新 `aiskill`。参考 self-improvement 类 skill 的成熟模式，但不复制第三方源码。
- `wuyong-task-context`：作为 wizard 内部能力，分配全局任务编号、维护恢复索引、task-kb 和 lease，让另一个 Codex 可用 `使用 $wuyong-task-wizard 123456` 继续同一任务。

## v0.3 Hardening

v0.3 的目标是让 v0.2 新增支撑 skill 具备：

- README
- install scripts
- self-tests
- cluster audit
- version consistency

所有登记在 `wuyong-skill-versions.md` 的 `wuyong-*` skill 都应可安装、可自检，并通过本地集群审计。

集群说明、playbook、模板和 upstream audit 入口：

- [WUYONG_SKILL_CLUSTER.md](./WUYONG_SKILL_CLUSTER.md)
- [playbooks/autotest-mvp.md](./playbooks/autotest-mvp.md)
- [templates/work-order/template.md](./templates/work-order/template.md)
- [templates/evidence-manifest/template.md](./templates/evidence-manifest/template.md)
- [templates/knowledge-update-proposal/template.md](./templates/knowledge-update-proposal/template.md)
- [upstream-audits/mattpocock-skills.md](./upstream-audits/mattpocock-skills.md)
- [upstream-audits/hmex.md](./upstream-audits/hmex.md)
- [upstream-audits/andrej-karpathy-skills.md](./upstream-audits/andrej-karpathy-skills.md)
- [upstream-audits/khazix-neat-freak.md](./upstream-audits/khazix-neat-freak.md)

## v0.4 Cluster Flow Dry-Run

验证 Wuyong Skill Cluster 支撑 skill 的链路：

```bash
python3 scripts/run_cluster_flow_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest
```

dry-run 使用 synthetic fixture，不访问真实项目、不修改 `CONTEXT_ROOT`、不写 raw evidence，只验证标准文档输出和 context / artifact / knowledge 分流。

## v0.5 Prompt Pack & Runbook

渲染标准启动 prompt：

```bash
python3 scripts/render_prompt_pack.py --list
python3 scripts/render_prompt_pack.py --name healthcheck
python3 scripts/run_prompt_pack_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest
```

Prompt pack 位于 [prompt-packs/](./prompt-packs/)，只使用占位符，不保存真实项目路径、真实受限路径或真实私有任务上下文。

## v0.6 Profile & Path Contract

使用 local dry-run profile 渲染 prompt：

```bash
python3 scripts/validate_profile.py profiles/examples/local-dry-run.example.json
python3 scripts/render_prompt_pack.py --name playdown-plan-only --profile profiles/examples/local-dry-run.example.json --var BIG_TASK="Synthetic plan-only task"
python3 scripts/run_profile_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest --include-profile-selftest
```

Profile 示例位于 [profiles/examples/](./profiles/examples/)，只保存 local dry-run example。真实 profile 应放在仓库外部，不提交到 `aiskill`。

## v0.7 CI & One-Command Healthcheck

本地一键验证：

```bash
python3 scripts/run_all_checks.py --mode quick
python3 scripts/run_all_checks.py --mode current-install --format json --summary-only
python3 scripts/run_all_checks.py --mode full --format json --summary-only
python3 scripts/run_all_checks.py --mode full-install --format json --summary-only
python3 scripts/run_all_checks.py
python3 scripts/run_all_checks.py --include-install
python3 scripts/run_all_checks.py --include-current-install  # advanced: full/default check plus current install
python3 scripts/wuyong_skill_versions.py verify --check-installed
python3 scripts/run_agent_broker_selftest.py
python3 scripts/run_broker_sqlite_robustness_selftest.py
python3 scripts/run_parallel_broker_flow_selftest.py
python3 scripts/run_task_wizard_parallel_route_selftest.py
python3 scripts/run_task_wizard_supervisor_flag_selftest.py
```

如果 Windows 主机上的 SafeNet 类保护使 `run_tracked_python.py` 把仓库内正常
`.pyc` 误判为受保护源码，可使用同参数的兼容入口：

```powershell
py -3 scripts/run_all_checks_protected.py --mode full --format json --summary-only
```

该入口只为 canonical `run_all_checks.py` 建立禁写 implicit bytecode、随机且位于仓库外
的 owner 目录与嵌套 pycache，然后原样委派参数；POSIX owner/mode 和创建后两层目录
identity 会复验，claim 后篡改会 fail closed。正常退出与 child failure 会删除完整归属
目录；恢复只处理固定路径或 `temp_root` 直接子项中的同 identity 迁移，更深/逃逸迁移
按 ownership-ambiguous 保留，不做不受控递归扫描，非归属替换物也不会被删除。setup
阶段不调用 child/plugin；同一身份的恶意进程主动
抢占最初 `mkdir → identity` 窗口不属于该兼容 launcher 的威胁模型，不得宣称已覆盖。
当前受保护 Windows/Git 自测可稳定接近 300 秒，因此该入口在调用方未显式设置
CLI / environment override 时使用 canonical 已有的 `--check-timeout-seconds 600`
作为外层防挂死预算；有效的 argparse 缩写也视为显式 override。它不修改内部测试
timeout，不复制检查计划，也不放宽完成标准。CI 的 validate job 为连续 full 与
full-install 预留 60 分钟总体预算，单项 watchdog 仍保持上述 600 秒合同。

CI:

```text
.github/workflows/ci.yml
```

## v0.8 Execution Skill Expansion

新增执行期 skill：

- `wuyong-tdd-slice`
- `wuyong-diagnose-loop`
- `wuyong-operation-guardrails`
- `wuyong-knowledge-distiller`

这些 skill 用于 vertical slice 实现、失败诊断、操作防护和知识提炼。

新增 prompt packs：

- `tdd-slice`
- `diagnose-loop`
- `operation-guardrails`
- `knowledge-distill`

## v0.9 Synthetic Execution Flow Selftest

验证 execution skills 的 deterministic 链路：

```bash
python3 scripts/run_execution_flow_selftest.py
python3 scripts/audit_skill_cluster.py --include-execution-flow-selftest
python3 scripts/run_all_checks.py
```

## v1.0 Release Candidate

`v1.0-rc1` freezes the current cluster as an installable, self-testable, prompt-renderable, profile-aware, CI-covered local skill suite.

Release scope:

- 16 repo-managed `wuyong-*` skills
- 19 prompt packs
- synthetic profile examples
- cluster-flow and execution-flow selftests
- one-command healthcheck through `scripts/run_all_checks.py`
- CI coverage through `.github/workflows/ci.yml`

Release notes:

- [RELEASE_NOTES_V8.3.md](./RELEASE_NOTES_V8.3.md)
- [RELEASE_NOTES_V8.2.md](./RELEASE_NOTES_V8.2.md)
- [RELEASE_NOTES_V7.5.md](./RELEASE_NOTES_V7.5.md)
- [RELEASE_NOTES_V7.4.md](./RELEASE_NOTES_V7.4.md)
- [RELEASE_NOTES_V7.3.md](./RELEASE_NOTES_V7.3.md)
- [RELEASE_NOTES_V7.1.md](./RELEASE_NOTES_V7.1.md)
- [RELEASE_NOTES_V7.0.md](./RELEASE_NOTES_V7.0.md)
- [RELEASE_NOTES_V4.3.md](./RELEASE_NOTES_V4.3.md)
- [RELEASE_NOTES_v1.0-rc1.md](./RELEASE_NOTES_v1.0-rc1.md)

Release candidate validation:

```bash
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/audit_skill_cluster.py --include-all-checks
python3 scripts/run_all_checks.py --include-install
```

## v1.1 Interactive Task Wizard

最简单的使用方式是在 Codex 中说：

```text
使用 $wuyong-task-wizard
```

Wizard 会用中文编号选项继续收集目标、路径、资料、边界和验收。

## v1.2 Conversation-First Task Wizard

`wuyong-task-wizard` 现在支持直接空白激活：

```text
使用 $wuyong-task-wizard
```

Wizard 会立即进入对话式任务入口，整理当前已知、当前缺失，并最多先问 5 个编号选项或关键问题；它不会要求用户先理解 prompt packs。

## v1.3 Bug Fix Discipline

新增 bug 修复纪律入口：

- `wuyong-bugfix-discipline`
- `prompt-packs/bugfix-discipline.md`
- `scripts/run_bugfix_discipline_selftest.py`

当前 required prompt pack 数量以 `prompt-packs/index.md` 和 `selftests/prompt-packs/required-packs.txt` 为准。当前 repo-managed `wuyong-*` skill 数量以 [wuyong-skill-versions.md](./wuyong-skill-versions.md) 为准。

## v1.4 Unified Interactive Task Wizard

`wuyong-task-wizard` 成为唯一用户可见入口。历史 v1.4 曾使用中文编号主菜单；当前公开行为已收口为 no-menu：空白激活时询问任务描述或缺失边界，wizard 先做 Instruction Analysis，再选择内部 route template 并生成 Slice Contract。

## v1.5 Orphan Codex Takeover

`wuyong-task-wizard` 的历史主菜单曾在 v1.5 新增承接已有 Codex / 无上下文任务；当前该能力是 `takeover` 内部 route / legacy audit compatibility label，不是公开菜单项。

该模式默认只读，先冻结现场、重建事实、生成 Takeover Report，再由用户选择只生成报告、创建上下文、plan-only、继续执行或停止。

## v1.6 Default Closeout Sync

新增内部默认收尾同步能力：

- `wuyong-closeout-sync`
- `prompt-packs/closeout-sync.md`
- `scripts/run_closeout_sync_selftest.py`

`wuyong-task-wizard` 仍然是任务执行入口。当前不显示固定公开主菜单；所有任务分支在最终输出前默认运行 closeout checkpoint，检查 README / AGENTS.md / docs、CONTEXT_ROOT、ARTIFACT_ROOT 和 KNOWLEDGE_ROOT proposal。默认只输出报告和 proposal；真实写入前必须明确确认。

## v1.7 Root Layout Detection

`wuyong-task-wizard` 增加 Root Layout Detection：

- `wuyong-task-wizard/references/root-storage-layout.md`
- `wuyong-task-wizard/templates/path-contract-template.md`
- `wuyong-task-wizard/templates/root-migration-proposal-template.md`

它支持已有 `CONTEXT_ROOT` 的兼容式迁移、空 `ARTIFACT_ROOT` 初始化，以及 KNOWLEDGE_ROOT README / AGENTS 优先策略。用户确认前不迁移、不初始化、不直接写 KNOWLEDGE_ROOT。

## v1.8 Code Analysis Menu

`wuyong-task-wizard` 当时新增代码分析入口；当前行为是 no-menu Instruction Analysis，相关请求会进入 `code-analysis` 内部 route。代码分析可覆盖前端代码、后端代码、接口 / 数据流、测试覆盖和只做代码地图。其中前端代码分析以 `wuyong-code-map` 为统一图谱底座，并内部路由到 `wuyong-frontend-business-map` 作为前端 adapter；业务地图 / 业务知识图谱路线使用根级 `wuyong-business-map`，必要时再内部调度前端 adapter。用户仍然只需要记住 `$wuyong-task-wizard`。

## V5.0 Agent-Friendly Project Starter

`wuyong-task-wizard` 保留 agent-friendly project lifecycle gate，但它不是默认主菜单项。只有用户明确请求创建 agent-friendly 新项目、scaffold project 或初始化项目骨架时，才进入 explicit optional gate。默认模式是 `new-project.agent-friendly-plan`，只输出项目目标、目录结构、first vertical slice、allowed/no-touch 和 validation plan。用户确认目标目录、写入授权、文件清单、allowed_paths、no_touch_paths 和 validation commands 后，才可进入 `new-project.agent-friendly-scaffold`，使用 `templates/agent-friendly-project/` 和 `scripts/scaffold_agent_friendly_project.py` 生成骨架。scaffold 不覆盖已有文件，不初始化 git，不 commit，不 push，不创建 PR。

## V6.1 Publish Push Route

`wuyong-task-wizard` 保留提交、push、PR 和 publish lifecycle gate，但它不是默认主菜单项。只有用户明确提出相应动作时才进入 Publish Package Gate；原始指令就是对应动作授权，不重复询问，force push 仍禁止。执行前检查 git 状态、变更范围、Verification Gate、Change Impact Review 和 Human Ownership Gate。提交代码默认排除 `codex_context/` 和 `codex_artifact/`；只有明确授权提交 context/artifact，才可纳入已审查且位于 allowed paths 的运行态文件。raw evidence 和 credential materials 不自动提交。

Git 分支策略：没有用户显式的 branch-creation 指令时，不得私自创建新分支，也不得为了规避 `main` 而创建保护性或范围性分支。用户明确授权 commit / push `main` 时，允许直接提交并 push `main`；默认仍是不 commit、不 push，force push 始终禁止。

## v1.8 Observational Context Compression

v1.8 增加 TACO-inspired、no-vendor 的 observational context compression：

- `scripts/context_observation_compressor.py`
- `scripts/context_observation_intake.py`
- `scripts/context_observation_taxonomy.py`
- `scripts/observation_parsers/`
- `scripts/context_observation_gain.py`
- `scripts/observation_rewrite_plan.py`
- `scripts/wuyong_observe.py`
- `scripts/run_context_observation_compressor_selftest.py`
- `scripts/run_observation_parser_taxonomy_selftest.py`
- `scripts/run_context_observation_intake_selftest.py`
- `scripts/run_context_observation_gain_selftest.py`
- `scripts/run_observation_rewrite_plan_selftest.py`
- `scripts/run_wuyong_observe_selftest.py`
- `templates/context-compression-rule/`
- `external-projects/taco-observational-context-compression.md`

该能力只迁移 TACO 的核心思想：安全优先 filter chain、`CompressionRule` schema、seed rules、confidence / complaint counters、`uncovered_big_output` 信号和 metadata-only event log。raw evidence 留在 `ARTIFACT_ROOT`，`CONTEXT_ROOT` 只写 compressed Markdown；`KNOWLEDGE_ROOT` 默认只生成 rule proposal。

release/V6.0 补充 RTK-inspired Observation Intake Layer：raw stdout/stderr 先落 `ARTIFACT_ROOT/raw-output/`，再生成 compressed observation、metadata、summary 和 `runtime-output-ledger.jsonl` 到 `CONTEXT_ROOT`。该吸收只保留 command-output-before-context、artifact full-output recovery、metadata-only gain ledger、taxonomy / parser modules、conservative suggest-mode planner 和 explicit streaming wrapper；不吸收 RTK hook install、telemetry、auto rewrite default、economics dashboard 或 Rust CLI 产品形态。gain 统计只读本地 event metadata，不联网，不 telemetry；rewrite planner 只能 suggest；wrapper 只能显式调用并受 Policy Decision / Resume Gate 约束。错误保真优先于 token saving。

从 release/V4.4 hardening 起，wizard 真实执行阶段的每一次任务产出都必须经过 Runtime Output Sync Gate：raw evidence / full output 写入当前工程项目级 `ARTIFACT_ROOT`，compressed observation / ledger / summary / manifest / links 写入当前工程项目级 `CONTEXT_ROOT`，不得 fallback 到全局 context/artifact；可复用结论默认先写 `CONTEXT_ROOT` proposal artifact。只有治理和授权允许时才写全局 `KNOWLEDGE_ROOT` proposal index / metadata，否则写 blocked reason。没有 runtime record / planned record 和 TACO / RTK cleaning status 的产出不能声明为已同步或可恢复。

Publish Package Gate：wizard 任务内出现 commit / push / 发布请求时，必须先完成 Closeout Sync、Runtime Output Sync、Change Impact Review 和 Verification Gate；用户明确说 `提交`、`commit`、`push`、`提交并push` 时，该指令本身就是对应动作授权，不要再要求重复编号确认。只有范围不清、未明确同时授权 commit 与 push、提交包包含未授权路径或危险动作时，才请求最小补充确认。提交代码默认排除 `codex_context/` 和 `codex_artifact/`；只有明确授权提交 context/artifact，`CONTEXT_ROOT` / `ARTIFACT_ROOT` / `KNOWLEDGE_ROOT` 中已授权且位于 allowed paths 的 repo-local 文件才可进入提交包。

## v1.8.1 Task Wizard Habit Re-Entry

在 Managed Workflow 的 closeout checkpoint、下一 slice、Worker wave 或 resume 前，必须重新检查当前 Slice Contract、Execution Gate 和 Verification Gate；普通 Direct Execution 不创建该 checkpoint。上一阶段的 Habit Mode Status 不能直接复用；canonical habit 统一解析 lite/full/ultra。Ultra 的 target 8 与 effective 0..8 必须明文记录，低于 8 要 Downshift；agent evidence 是 activation evidence，不能替代 slice 验收证据。

## V7.3 Adaptive Concurrency Contract

V7.3 将 adaptive concurrency 收口为可审查的 planner metadata：它定义 habit gate 和 codexmgr 如何描述并发计划，不启动真实 worker，不恢复旧 Supervisor / broker，也不替代外层 runtime scheduler。所有扩容必须从 materialized ready work unit 开始；角色清单、未拆解计划或抽象愿望不能算 ready work。

Planner 字段要求：

- `serialization_waves`：按依赖、路径冲突、资源冲突和风险串行化后的 wave。
- `runnable_now`：当前 wave 中可立即运行且互不冲突的 work units。
- `deferred_work_units`：因依赖、冲突、容量、风险或 task ceiling 推迟的 work units。
- `runnable_width`：当前 `runnable_now` 的可并发宽度。
- `desired_target_agent_count` / `effective_target_agent_count`：期望和实际 cohort 目标，目标必须有限；当前可立即分配的 batch 由 `runnable_now`、`runnable_width` 和 `spawn_batch_size` 约束。
- `task_agent_ceiling`：任务级显式上限；为空时仍受 runtime capacity、风险和冲突约束。
- `no_static_agent_ceiling`：只表示没有 mode 静态硬上限；legacy metadata 缺失该字段时显示 `unknown`，不得默认 true。

codexmgr 是这些 metadata 的 canonical 本地展示面和 SQLite authority。它只展示 metadata、summary 和 artifact links，不添加 spawn / kill / shell / git / tmux / browser / commit / push 执行入口。独立说明见 [RELEASE_NOTES_V7.3.md](./RELEASE_NOTES_V7.3.md)。

## V7.4 Adaptive Concurrency Metadata Enforcement

V7.4 是 V7.3 contract 的发布身份和 enforcement 补强：它要求 habit-lite / full / ultra 的 `SKILL.md`、`config.yaml` 和 capability scheduling metadata 使用同一套 planner 语义，但仍不实现真实 scheduler。V7.5 新增 canonical `wuyong-habit`，旧三个 habit skill 保留为 compatibility entries，并严格映射到 canonical profile。真实 spawned sub-agent / Codex worker 的生命周期仍由当前 runtime 或外层系统负责。

V7.4 migration 要点：

- habit lite/full/ultra 的 declared baseline 分别是 2/4/8；Ultra 当前合同以 declared/concurrent/refill target 8、effective range 0..8 为准。
- adaptive concurrency 不等于无限 spawn；Ultra 上界为 8，lite/full 也受 finite runtime/task/verification capacity 约束。
- `no_static_agent_ceiling` 不等于无限 spawn；每轮必须给出有限 `desired_target_agent_count` / `effective_target_agent_count`。
- `execution_plan_status` 用于区分 `allowed`、`blocked` 和 `planning_required`。
- ready work 必须 materialize 成 work unit，至少包含 `work_unit_id`、scope、allowed/no-touch 路径、依赖、风险、resource class、verification hint 和 state。
- planner 必须输出 dependency-aware `serialization_waves`、当前 `runnable_now`、`deferred_work_units`、`runnable_width` 和 `spawn_batch_size`。

这些字段是 metadata enforcement 和审查输入，不能替代 Slice Contract、Policy Decision、agent runtime evidence、Verification Gate 或 Change Impact Review。独立说明见 [RELEASE_NOTES_V7.4.md](./RELEASE_NOTES_V7.4.md)。

## V4.3 Capability Metadata & Routing Observability

V4.3 在不新增公开入口、不新增额外 wizard 菜单项的前提下，增加机器可读 capability metadata 和路由可观测性。当前行为统一为 no-menu：用户直接描述任务，wizard 记录 Routing Decision Record 并选择内部 route template；scaffold、commit、push、PR 和 publish 作为 explicit optional lifecycle gates，不扩展公开入口：

- 每个登记在 `wuyong-skill-versions.md` 的 repo-managed skill 都维护 `skill.capability.json`。
- `registry/wuyong-skill-capabilities.json` 是由版本 registry 和 per-skill metadata 生成的派生索引，不替代版本 source of truth。
- `wuyong-task-wizard` 的 `Task Wizard Output` 包含 Routing Decision Record，用于解释内部路由、habit mode、risk summary、approval gates 和 fallback reason。
- `wuyong-skill-auditor`、`run_all_checks.py` 和 CI 覆盖 capability 校验、registry freshness、trigger eval 和 routing consistency。
- 独立发布说明和 checklist 见 [RELEASE_NOTES_V4.3.md](./RELEASE_NOTES_V4.3.md)。

核心校验：

```bash
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_trigger_eval_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/audit_skill_cluster.py --include-v1-8
```

## v1.9 Task Wizard Correction/Install Visibility

`wuyong-task-wizard` 启动、规划、执行、验证和 closeout 前必须内部使用 `wuyong-correction-memory`，并输出 Correction Memory Status；同时继承 habit mode 的 10 秒首条进度、约 30 秒持续进度、总耗时和北京时间要求。健康检查新增当前 `CODEX_HOME` 安装一致性检查，用 VERSION 和文件内容哈希发现“仓库有 skill 但 Codex 当前运行时不可见”或“已安装 skill 旧内容漂移”。

## v2.0 Task Wizard Active Route Skills

`wuyong-task-wizard` 的一级路由必须先生成 Slice Contract。当前默认一级路由为 6 项；内部支撑能力按需启用，只有产生对应产物证据后才允许把对应 skill 标为 `used`。没有证据时只能写 required / conditional-pending / partial / blocked / not-applicable。agent evidence 不能替代 verification evidence。

## v2.3 Healthcheck Modes

健康检查仍由 `wuyong-task-wizard` 的 no-menu Instruction Analysis 路由，不会新增独立公开入口，也不会要求用户选择内部 skill 名称。健康检查现在有 4 个内部二级模式：

1. 快速检查
2. 当前 Codex 安装一致性检查
3. 完整检查
4. 完整检查 + 临时安装

`wuyong-skill-auditor` 在二级模式确定并实际运行 audit / checks 前只能是 `conditional-pending`；运行后才可凭 command evidence 标为 `used`。`scripts/run_all_checks.py` 支持 `--mode quick|current-install|full|full-install`，JSON 输出包含 metadata、summary 和 checks，适合作为 wizard 的 structured evidence。

## v2.1 Task Context Resume

新增内部支撑 skill：

- `wuyong-task-context`
- `prompt-packs/task-context.md`
- `scripts/run_task_context_selftest.py`

`wuyong-task-wizard` 仍然是任务执行入口；普通启动不显示固定菜单，而是先做 Instruction Analysis。普通 Direct Execution 只使用轻量内部 slice，不分配 6 位任务编号，也不写 closeout footer。只有用户要求持久化、Managed Workflow、bounded loop 或 takeover/resume 才分配/恢复任务编号；另一个 Codex 输入该编号时进入 `# Task Resume`，检查 task-record、resume-card、latest-run、task-kb、lease 和当前 Slice Contract 后继续。


### `wuyong-habit`

定位：canonical habit execution contract，统一提供 lite / full / ultra 三种 profile。

主要能力：

- 把 skill 名称和 execution profile 分开，统一输出 `canonical_habit_skill: wuyong-habit` 与 `habit_profile`
- lite/full/ultra 的 declared baseline 分别为 2/4/8；Ultra effective range 固定为 0..8
- canonical habit 保留 adaptive planning；Ultra 的 mode hard ceiling 为 8，所有 profile 都受有限 runtime/task/verification capacity 约束
- profile resolution、dependency-aware waves、cleanup、agent evidence、publish boundary 和 lifecycle gate 共享同一套 canonical implementation
- plan-only、菜单、澄清、question、缺少 Slice Contract 或缺少授权边界时不启动 agent
- Playdown 仍然一次只激活一个 slice，ultra 只增强当前 active slice 内部并发
- commit / push / PR 不参与 profile 判定，publish 阶段由单一 Integration / Publish Owner 通过 Publish Gate 执行

兼容 profile surface：lite/full 为内部 modules，Ultra 是公开可发现 modifier；三者都由 canonical habit 解析：

- `wuyong-habit-lite` -> `wuyong-habit + profile=lite`
- `wuyong-habit-full` -> `wuyong-habit + profile=full`
- `wuyong-habit-ultra` -> `wuyong-habit + profile=ultra`

安装：

```bash
```

自检：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-habit/scripts/self-test.sh
bash wuyong-task-wizard/internal-modules/wuyong-habit-lite/scripts/self-test.sh
bash wuyong-task-wizard/internal-modules/wuyong-habit-full/scripts/self-test.sh
bash wuyong-habit-ultra/scripts/self-test.sh
```

### `wuyong-task-playdown`

定位：把大型工程、迁移、验证或长期推进任务拆成可审计、可恢复、可收口的串行任务链。

主要能力：

- Recovery-Aware Serial Task Orchestrator
- Supervisor 唯一写全局状态
- one-shot Worker 单任务文件通信
- 三阶段任务执行：prepare / execute / finalize
- gate 验收
- blocker 诊断
- recovery wave
- final-blocker-audit
- final_summary 收口
- Developer Context Refresh 后从最近 checkpoint 续跑
- 默认 Worker 使用 `wuyong-habit` + `profile=lite`
- 任务量大、多阶段、高风险或需要广泛验证时升级到 `profile=full`
- 当前 Worker task 明确是大型全仓 code-map、接口 / 数据流全局分析，或指定 `execution_mode: ultra` / `parallelism_profile: adaptive-code-map` 时，可在该单个 Worker task 内部使用 `profile=ultra`
- plan-only、只读扫描、上下文整理和需求澄清阶段不启动 agent 或使用 lite profile 的 no-spawn 计划
- `ARTIFACT_ROOT` 存放 raw logs、截图、trace、JSON、录屏、二进制证据和 Worker 原始输出
- `CONTEXT_ROOT` 只存 Markdown 摘要、handoff、run summary、evidence manifest 和 artifact links

AI 需要了解细节时读取：

- [wuyong-task-wizard/internal-modules/wuyong-task-wizard/internal-modules/wuyong-task-playdown/MODULE.md](./wuyong-task-wizard/internal-modules/wuyong-task-wizard/internal-modules/wuyong-task-playdown/MODULE.md)
- [wuyong-task-wizard/internal-modules/wuyong-task-playdown/VERSION](./wuyong-task-wizard/internal-modules/wuyong-task-playdown/VERSION)
- [wuyong-task-wizard/internal-modules/wuyong-task-playdown/README.md](./wuyong-task-wizard/internal-modules/wuyong-task-playdown/README.md)
- [wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/workspace-structure.md](./wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/workspace-structure.md)
- [wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/task-plan.md](./wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/task-plan.md)
- [wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/worker-bus.md](./wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/worker-bus.md)
- [wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/recovery-loop.md](./wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/recovery-loop.md)
- [wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/schema.md](./wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/schema.md)

安装：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/install.sh
```

自检：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/self-test.sh
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/run_selftests.py --case all
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/assert_selftests.py --case all
```

空调用提示词：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py activation-prompt
```

## 安装本仓库 Skill

安装所有仓库登记的 `wuyong-*` skill。根目录 `install.*` 是兼容 wrapper，会按当前系统转到对应平台目录：

```bash
bash install.sh
```

macOS 真实入口：

```bash
bash platform/macos/install.sh
```

Linux 真实入口：

```bash
bash platform/linux/install.sh
```

Windows PowerShell：

```powershell
.\install.ps1
```

Windows 真实入口：

```powershell
.\platform\windows\install.ps1
```

Windows 安装会默认运行 `scripts\codex_tui_keymap_guard.py --format json` 做 check-only 检查，不写用户 `config.toml`。如果要把当前 Codex profile 的 `Ctrl+T` transcript overlay keymap 禁用写入配置，必须显式运行：

```powershell
.\install.ps1 --fix-codex-tui-keymap
```

默认安装到：

```text
${AISKILL_SKILLS_ROOT:-$HOME/.agents/skills}/<skill-name>
```

Windows 默认对应：

```text
$env:AISKILL_SKILLS_ROOT 或 $HOME\.agents\skills
```

安装脚本会扫描根目录下带 `SKILL.md` 且有平台安装脚本的 `wuyong-*` skill 并逐个安装。默认使用 symlink；如果 symlink 不可用会 fallback copy。Codex 登录态仍保存在各 profile 的 `CODEX_HOME`，不要共享 `auth.json`。

根安装器会按 [external-projects/wuyong-external-capabilities.json](./external-projects/wuyong-external-capabilities.json) 确保默认 external provider；默认集合只有 CLI-Anything 与 Ralph Loop。Superpowers 为显式可选 provider：

- Superpowers：默认不检测、不安装、不注册已有 clone、不校验 method hashes；只有 `--with-superpowers|--check-superpowers|--plan-superpowers-install` 才执行现有 trust verification；
- CLI-Anything：使用 HKUDS 官方仓库固定 tag/commit，并在仓库外临时目录、事务私有 `CODEX_HOME` 中调用其 Codex installer，复验后才认领正式 skill root；
- Ralph Loop：先验证已有 canonical pipx / Python 安装并执行真实 `--version` 烟测；缺失时校验 manifest 锁定的完整 wheel 闭包，在 `$CODEX_HOME/external-providers/ralph-loop/0.6.0` 创建隔离 venv，以 `--no-index --no-deps` 安装并复验。

已识别安装永不自动升级、降级或覆盖；同名命令不足以证明 provider identity。`ensure` 继续使用跨进程租约和安全回滚。默认 required provider 缺失或复验失败时 fail closed；可选 Superpowers 未选择或缺失不影响默认安装。`--scope repo` 不写用户级外部依赖。

可选参数：

```text
--scope user        默认，安装到 $HOME/.agents/skills
--scope codex-home  显式安装到 $CODEX_HOME/skills
--scope repo        只输出 repo-local 使用提示，不自动污染 repo
--link              使用 symlink，默认
--copy              使用复制
--fix-codex-tui-keymap
                    写入 Codex TUI keymap 修复；Windows 安装默认不启用
--no-fix-codex-tui-keymap
                    兼容参数；当前 Windows 默认就是只检查和提示，不写用户 config.toml
--skip-codex-tui-keymap-check
                    跳过 Windows 安装期 Codex TUI keymap 检查
--skip-external-dependencies
                    完整跳过默认 external provider 的检测与安装（兼容参数）
--check-external-dependencies
                    只读检测 provider identity/status 后退出
--plan-external-dependencies
--dry-run-external-dependencies
                    只读输出缺失 provider 的固定安装计划后退出
--offline-external-dependencies
                    禁止联网补装；缺失 provider 时 fail closed
--with-superpowers
                    显式把 Superpowers 加入本次 ensure
--check-superpowers
                    只读检测 Superpowers identity/status 后退出
--plan-superpowers-install
                    只读输出 Superpowers 固定安装计划后退出
```

CI 或自测若只验证 installer 路由、不得访问外部 provider，可设置 `WUYONG_SKIP_EXTERNAL_DEPENDENCIES=1`；它等价于 `--skip-external-dependencies`。普通默认安装不会触碰 Superpowers。

安装单个 skill 前，安装脚本必须先卸载目标 skills root 下已有的同名 skill 目录；不得把旧目录改名为 `<skill-name>.backup.<timestamp>` 继续留在 `skills/` 下。需要 profile-local skill 时必须显式 `--scope codex-home`，或显式设置 `AISKILL_SKILLS_ROOT="$CODEX_HOME/skills"`。

所有登记 skill 都应提供：

- `scripts/install.sh`、`scripts/install.ps1`、`scripts/self-test.sh`、`scripts/self-test.ps1` 兼容 wrapper
- `scripts/macos/install.sh`、`scripts/macos/self-test.sh`
- `scripts/linux/install.sh`、`scripts/linux/self-test.sh`
- `scripts/windows/install.ps1`、`scripts/windows/self-test.ps1`

## 版本管理

查看仓库版本、索引版本和本机安装版本：

```bash
python3 scripts/wuyong_skill_versions.py list
```

JSON 输出：

```bash
python3 scripts/wuyong_skill_versions.py list --format json
```

校验仓库版本索引：

```bash
python3 scripts/wuyong_skill_versions.py verify
```

校验本地 skill 集群结构：

```bash
python3 scripts/audit_skill_cluster.py
```

同时校验本机安装版本：

```bash
python3 scripts/wuyong_skill_versions.py verify --check-installed
```

版本规则：

- 每个 `wuyong-*` skill 必须有自己的 `VERSION`
- [wuyong-skill-versions.md](./wuyong-skill-versions.md) 的 fenced JSON 注册表必须登记所有本仓库保留的 `wuyong-*` skill
- `scripts/wuyong_skill_versions.py verify` 必须通过

## 外部 Skill

互联网第三方 skill 不在本仓库保存源码。需要查看说明、来源链接或安装命令时读取：

- [EXTERNAL_SKILLS.md](./EXTERNAL_SKILLS.md)

AI 处理外部 skill 时：

1. 只使用 `EXTERNAL_SKILLS.md` 中列出的官方页面、GitHub 链接或安装命令。
2. 不要假设本仓库有第三方 skill 源码。
3. 不要在本仓库新增第三方源码副本。
4. 根 `install.*` 默认只补装 required provider（CLI-Anything、Ralph Loop）；Superpowers 只有显式 `--with-superpowers` 才允许 detect/install/verify。
5. CLI-Anything 指 HKUDS 官方项目：<https://github.com/HKUDS/CLI-Anything>；Codex canonical 安装入口是上游 bundled installer，不再把旧 `npx skills add` 写成 source of truth。
6. Ralph Loop canonical provider 是 PyPI distribution `ralph-loop` / `iwebercodes/ralph`；`JH427/ralph-codex` 是不同项目，不能互相冒充 identity。
7. Multica self-hosting 指 `multica-ai/multica` 官方自托管指南：<https://github.com/multica-ai/multica/blob/main/SELF_HOSTING.md>；它是外部 agent runtime / CLI daemon 平台，涉及 Docker、daemon、浏览器登录和本机 agent CLI 发现，安装前必须确认影响范围。

## 验证建议

整理或修改本仓库后，至少运行：

```bash
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/audit_skill_cluster.py
python3 scripts/run_cluster_flow_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest
python3 scripts/render_prompt_pack.py --list
python3 scripts/run_prompt_pack_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest
python3 scripts/run_profile_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest --include-profile-selftest
python3 scripts/run_execution_flow_selftest.py
python3 scripts/audit_skill_cluster.py --include-execution-flow-selftest
python3 scripts/run_task_wizard_selftest.py
python3 scripts/audit_skill_cluster.py --include-task-wizard-selftest
python3 scripts/run_task_wizard_supervisor_flag_selftest.py
python3 scripts/audit_skill_cluster.py --include-task-wizard-supervisor-flag-selftest
python3 scripts/run_frontend_business_map_selftest.py
python3 scripts/audit_skill_cluster.py --include-frontend-business-map-selftest
python3 scripts/run_closeout_sync_selftest.py
python3 scripts/audit_skill_cluster.py --include-closeout-sync-selftest
python3 scripts/run_all_checks.py --include-install
python3 scripts/audit_skill_cluster.py --include-all-checks
bash wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/self-test.sh
find . -path './wuyong-*/scripts/self-test.sh' -print -exec bash {} \;
```

如果改动了 `wuyong-task-playdown` 的执行协议，再运行：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/run_selftests.py --case all
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/assert_selftests.py --case all
```
