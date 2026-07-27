---
name: wuyong-runtime-foundation
description: aiskill 共享运行基础设施：为 wizard、habit、playdown、workflow、code-map 和 codereview 提供 runtime core、spawn driver、worktree adapter、agent result cache 和 runner primitives。
---

# wuyong-runtime-foundation

## 定位

- wuyong-runtime-foundation 是 aiskill 基础设施层，不是公开菜单项。
- 它不替代 wuyong-task-wizard；wizard 仍是唯一公开任务入口。
- 它不恢复旧 Supervisor / broker / bridge / worktree scheduler。
- 它不提供 tmux / browser / HTTP server / OS worker control plane。
- 它提供五个 foundation components：
  1. runtime core
  2. spawn driver
  3. worktree adapter
  4. agent result cache
  5. runner primitives
- wuyong-workflow-runtime 是它的高级消费者，不再拥有底层 runner。
- wuyong-habit 使用 spawn driver。
- wuyong-task-wizard / playdown 使用 runtime core 和 runner primitives。
- wuyong-code-map / codereview / project-specific analysis 可以使用 worktree adapter 和 result cache。
- 所有 foundation 能力必须遵守 Slice Contract、Policy Decision、Path Boundary、Runtime Observation Contract、Verification Gate、Change Impact Review 和 Human Ownership Gate。

## Project runtime root

将当前项目的 runtime foundation 固定到：

```text
CONTEXT_ROOT = <IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT = <IMPLEMENTATION_ROOT>/codex_artifact
RUNTIME_FOUNDATION_CODE_ROOT = <CONTEXT_ROOT>/wuyong-runtime-foundation
RUNTIME_FOUNDATION_ARTIFACT_ROOT = <ARTIFACT_ROOT>/aiskill-runtime
```

`<CONTEXT_ROOT>/wuyong-runtime-foundation/` 只能放 deterministic runtime code、schemas、templates、README、VERSION、runtime.policy.json、context-safe manifest 和 selftest fixtures。

`<ARTIFACT_ROOT>/aiskill-runtime/` 用于 runtime.sqlite、runs/、worktrees/、cache/、agent-results/、spawn-logs/、primitive-plans/、raw evidence links、validation output 和 closeout artifacts。

禁止 raw worker transcript、raw command output、raw test output、binary evidence 或 large JSON dump 写入 codex_context；raw evidence 不得写入 Markdown-only context。

初始化后的 code root 必须包含与 Wizard canonical Hash 一致的 `scope_guard.py` 和
`git_scope.py`。Verification 在命令前后使用同一临时 Scope Session 审计真实 Git Diff；
写任务必须比较两次审计的稳定 `actual_diff.task_diff_sha256`，任一侧缺失或值变化都阻断，
因此同一 Changed File 被验证命令继续改写也不能通过。只读任务没有 Changed Files 时
兼容缺少该指纹。Material Expansion 路径与授权 receipt 只能由该 Scope Session 审计
提供，不能由 execution contract 预加载；Verification capability context 必须绑定
Session、Contract、Diff、actual/claimed Files、路径限制、Dirty 授权、扩权 receipt、
Scope Map 和 Change Budget。部署 Runtime 不得回退导入 Mouse Skill 源目录，也不得
相信调用者自报 Changed Files。

`expected_write_roots` 是显式递归初始授权和持续监控根，不覆盖任何后代
`no_touch`；具体 initial `expected_write_paths` 和递归根内后代不会仅因位于业务 module
roots 外而消耗 unexpected module budget。Dirty Patch 无法证明保留时，只有用户明确
接受当前完整内容后，Session 才能签发 content-bound `authorize-dirty-waiver` receipt；
receipt 绑定 baseline/current fingerprint，并保留签发时 `task_diff_sha256`
provenance；被 waiver 文件内容变化即失效，其他文件变化仍由各自 Scope Map 和全局 task
Diff 审计。
Verification 只信任 live audit receipts，拒绝 caller 预载或拼装；waiver 必须报告
`waived_by_user`，不得声称原 Patch preserved 或 Verification `pass`。

## Runtime Foundation Components

### 1. runtime core

runtime core 负责 run_id / slice_id / wave_id / work_unit_id 状态机、pause / resume / retry / stop / closeout、context-safe manifest、event log、artifact routing、policy decision linkage、verification gate linkage 和 completion decision storage。

runtime core 不负责任意 shell 执行、直接 commit / push、启动 OS worker pool、绕过 Policy Decision，或把 cache 结论当 verified。

### 2. spawn driver

spawn driver 负责把 materialized work units 变成真实 agent delegation 请求，生成 spawn_request，记录 assignment 与 result，校验路径冲突、依赖和真实 agent identity，输出 agent_evidence summary。

最小 work unit / assignment 合同为：

```yaml
work_unit_id:
owned_paths:
dependencies:
acceptance:
integration_owner:
run_id:
spawn_request_id:
assignment_id:
runtime_agent_id: "" # 与 spawn_call_id 二选一；inflight 前必须有真实值
spawn_call_id: ""
status:
result_reference:
```

只有依赖已满足且 `owned_paths` 不冲突的 work units 才能并行。`runtime init-run`
生成 `run_id`；持久化非 dry-run plan 生成 `spawn_request_id` /
`assignment_id`，调用方在 bind 前登记 `result_reference`。这五个字段构成
authoritative binding；dry-run identity 不可 bind，上层必须原样复用。每次派发先让真实宿主以严格二选一的
`runtime_agent_id|spawn_call_id` 完成 Foundation bind，成功后才能镜像上层 ledger；
同一线程同时最多持有一个 inflight assignment。

结果必须精确匹配 `run_id`、`spawn_request_id`、`assignment_id`、`work_unit_id`、
`result_reference` 与已绑定的唯一 runtime identity。ingest 先通过 Foundation CAS，
成功后上层才可写 completion/cache。bind 失败时上层零执行、零镜像；ingest 失败保留
既有 inflight assignment 供 reconciliation，但 completion/cache 零写。完全相同的
bind replay 仅在 inflight 期间幂等；result replay 必须重放原始 incoming JSON bytes，
不能使用加入规范化/cache 字段的存档。任一 mismatch 或 legacy unbound
inflight/result 都 fail closed。终态后仅 `runtime_agent_id` 可串行复用，
`spawn_call_id` 不可复用。worker result 和 cache 始终只是 Verification Gate 的
evidence input。

`real_parallel_required` 的证据门槛高于 real delegation：至少两个不同
`assignment_id` 和两个不同 runtime identity；work units 依赖独立且路径无冲突；可信
`started_at` / `ended_at` 显示至少一对正时长执行区间重叠。单个 assignment、同一线程
串行复用或仅有 prompt/spawn 计划均不能满足。

driver 分级：

- dry-run：只生成 prompt packets，不启动 agents。
- host-mediated：foundation 生成 prompt packets，当前 Codex host 负责真实 subagent delegation，必须产生 runtime_agent_id 或 spawn_call_id evidence。
- auto-host-readonly：只读 work units 可默认尝试自动 delegation；如果 host 不支持真实 delegation，默认返回 `single_agent_fallback`，只有用户明确要求 `real_parallel_required` 才返回 blocked。
- host-mediated-gated：写任务默认进入 gated，必须有 Slice Contract、allowed_files / allowed_writes / no_touch、Policy Decision 和 verification_command。
- external-agent-driver-gated：默认 blocked。不得默认调用 codex exec、OpenAI API、shell worker、tmux、worktree worker、broker 或 Supervisor。

### 3. worktree adapter

worktree adapter 负责 Git worktree / commit / branch / tag 的隔离分析与候选 patch 隔离，不是旧 worktree scheduler。

read-only worktree scan 用于分析 branch / commit / tag / PR / commit range，适合 readonly ref history analysis；它可以创建 detached read-only worktree 或用 git show / git diff 轻量模式，但不自动修改文件、不自动 merge、不自动 commit / push。

`readonly-scan` 是 policy-level read-only：foundation 和调用者承诺不修改目标源码、不自动 merge、不 commit、不 push；Git worktree 本身不是 OS-level immutable sandbox，也不隔离数据库、进程、端口、环境变量、凭据或全局缓存。需要更强隔离时必须另行设计 sandbox / container gate，不能把 worktree 当安全沙箱。

candidate patch worktree 只在写任务明确授权时启用。worker 可产出 patch summary / diff proposal；单一 Integration Owner 负责合并；worker 不 commit、不 push；auto merge 默认禁止。

Worktree 由风险驱动：多 agent 写、跨模块高风险修改、脏工作区或用户明确要求隔离时才建议 worktree；普通 `write_candidate` 留在 current workspace，不因“可能写文件”被强制隔离。

worktree adapter 输出 worktree_id、source_repo、source_ref、commit_sha、worktree_path、mode、allowed_paths、no_touch、cleanup_policy、evidence_links 和 status。

禁止旧 broker / bridge / worktree scheduler、tmux worker pool、自动 merge、worker commit / push、跨 Playdown slices 并发修改和 force push。

### 4. agent result cache

agent result cache 负责保存 agent / work_unit / verifier 的结构化结果，支持 resume、去重、verifier 复查、readonly ref matrix 结果复用、wizard takeover 事实重建和 workflow 多轮执行。

默认后端是 `<ARTIFACT_ROOT>/aiskill-runtime/runtime.sqlite`。raw result 文件放在 `<ARTIFACT_ROOT>/aiskill-runtime/agent-results/`；context 里只能写 cache summary 和 artifact links。

cache key 至少包含 repo_identity、branch / commit_sha / diff_hash、relevant_file_digests、work_unit_hash、prompt_template_hash、allowed_paths_hash、no_touch_hash、tool_policy_hash、model_profile / habit_profile、runtime_policy_version 和 verification_hint_hash。

cache 失效条件包括相关文件变更、commit/ref 变更、work_unit 变更、prompt template 变更、allowed/no_touch 变更、runtime policy 变更、tool policy 变更、previous result 是 partial / blocked / insufficient_evidence / conflict、TTL 过期。

cache 不能直接代表 done、verified、ready to publish、tests passed 或 safe to merge；cache 只能作为 evidence input，最终必须通过 Verification Gate。

宿主调用结果丢失时保留 Unknown Outcome Reconciliation：只有宿主确认 `confirmed-not-started` 才允许安全重试；`confirmed-completed` 进入 `awaiting_result_evidence`；仍未知时保持 `blocked_unknown_outcome`，不得盲目重放或写成完成。

### 5. runner primitives

runner primitives 是 wizard / playdown / workflow 共享的工作流积木，不只服务 workflow。

第一版固定 primitives：

- sequential_pipeline
- fan_out
- barrier_join
- adversarial_verify
- generate_and_filter
- tournament
- loop_until_done
- retry_failed
- commit_range_scan
- branch_matrix_scan
- cache_lookup
- cache_store
- cache_invalidate
- worktree_prepare
- synthesize
- closeout

每个 primitive 必须定义 name、when_to_use、when_not_to_use、inputs、outputs、required_policy_decision、allowed_artifact_writes、forbidden_operations、state_transition、evidence_requirement 和 failure_status。

如果任务需要 runner 不支持的 primitive，输出 unsupported_workflow_primitive 或 planning_required；不得让 AI 临时生成任意 Python/JS 并直接执行。

## Foundation CLI

project-local runtime code root 初始化后，统一入口为：

```bash
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py --runtime-root <RUNTIME_FOUNDATION_ARTIFACT_ROOT> <subcommand>
```

runtime root 解析优先级：

1. explicit `--runtime-root`
2. explicit `--artifact-root`
3. `WUYONG_RUNTIME_FOUNDATION_ARTIFACT_ROOT`
4. inferred cwd / `codex_artifact/aiskill-runtime`

支持：

- `status --implementation-root <IMPLEMENTATION_ROOT> --format json`
- `runtime init-run --slice-contract <slice-contract.json> --artifact-root <ARTIFACT_ROOT> --format json`
- `runtime show --run-id <run_id> --format json`
- `spawn plan --run-id <run_id> --work-units <work-units.json> --driver auto-host-readonly --format json`
- `spawn plan ... --host-capability available [--real-parallel-required]`
- `spawn bind --run-id <run_id> --spawn-request-id <request_id> --assignment-id <assignment_id> --work-unit-id <work_unit_id> --runtime-agent-id <agent_id>`
- `spawn emit-prompts --run-id <run_id> --output-dir <ARTIFACT_ROOT>/aiskill-runtime/runs/<run_id>/prompts --format json`
- `spawn ingest-result --run-id <run_id> --result <worker-result.json> --format json`
- `spawn reconcile-unknown --run-id <run_id> --spawn-request-id <request_id> --assignment-id <assignment_id> --work-unit-id <work_unit_id> --outcome still-unknown|confirmed-not-started|confirmed-completed`
- `cache lookup --cache-key <cache_key> --format json`
- `cache store --result <worker-result.json> --format json`
- `cache invalidate --scope <scope> --reason <reason> --format json`

`runtime_agent_id` 表示可复用的宿主线程，`assignment_id` 表示一次真实派发。串行 `followup_task` 可以复用同一 `runtime_agent_id`，但每个 work unit 必须绑定唯一、可由宿主核验的 `assignment_id`；同一线程不得同时持有两个 inflight assignment。`spawn ingest-result` 必须携带并匹配 `run_id`、`spawn_request_id`、`assignment_id`、`work_unit_id` 和已绑定的真实 agent identity，不接收未绑定 legacy result。
- `worktree plan --repo <repo_path> --refs <refs.json> --mode read-only --format json`
- `worktree decide --write-candidate [--risk-signals dirty-workspace,parallel-writes,high-risk-change,explicit-isolation]`
- `worktree create-readonly --repo <repo_path> --ref <commit_or_branch> --artifact-root <ARTIFACT_ROOT> --policy-decision allow --format json`
- `worktree cleanup-plan --worktree-id <worktree_id> --format json`
- `worktree cleanup --worktree-id <worktree_id> --policy-decision allow --format json`
- `primitive list --format json`
- `primitive validate --contract <primitive-contract.json> --format json`
- `primitive plan --contract <primitive-contract.json> --format json`

实现要求：Python 标准库优先，SQLite 使用 sqlite3，不引入外部依赖，不联网，不读取 secrets，不提交、不 push。worktree 相关命令可以调用 git，但必须通过 Policy Decision / explicit allowed route；selftest 使用临时 git repo。所有 CLI 必须支持 `--format json`；错误必须输出结构化 JSON，包含 status、error_code、message 和 recoverability。

## init_project_runtime.py

初始化当前业务工程：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/scripts/init_project_runtime.py \
  --implementation-root <IMPLEMENTATION_ROOT> \
  --context-root <IMPLEMENTATION_ROOT>/codex_context \
  --artifact-root <IMPLEMENTATION_ROOT>/codex_artifact \
  --format json
```

行为：

- 创建 `<CONTEXT_ROOT>/wuyong-runtime-foundation/`。
- 复制 `assets/runtime/` 下的 deterministic runtime code、schemas、templates、README、VERSION 和 runtime.policy.json。
- 创建 `<ARTIFACT_ROOT>/aiskill-runtime/`。
- 初始化 runtime.sqlite。
- 不覆盖用户改过的 runtime code，除非显式 `--force`。
- 默认不写 raw evidence、不创建 worktree、不启动 agent、不 commit / push。
- 输出 JSON manifest。

如果当前任务是在 aiskill 仓库里新增 foundation skill，而没有外部业务工程，selftest 使用临时 implementation root；不要把 aiskill 仓库误当成业务工程 runtime root，除非测试明确使用 tempdir。

## 按需读取

- `references/architecture.md`：需要解释 V8.0 foundation layer 架构时读取。
- `references/runtime-core.md`：需要 run/slice/wave 状态、manifest 或 artifact routing 时读取。
- `references/spawn-driver.md`：需要 spawn plan、agent evidence 或 driver 分级时读取。
- `references/worktree-adapter.md`：需要 branch / commit / tag / PR / commit range 隔离分析或候选 patch 隔离时读取。
- `references/agent-result-cache.md`：需要 cache key、cache lookup/store/invalidate 或 resume 复用时读取。
- `references/runner-primitives.md`：需要 primitive list、validate 或 plan 时读取。
- `references/project-root-layout.md`：需要初始化 project-local runtime root 时读取。
- `references/wizard-integration.md`：task-wizard 需要按需接入 foundation 时读取。
- `references/habit-integration.md`：habit 需要使用 spawn driver 时读取。
- `references/playdown-integration.md`：Playdown 需要 runner primitives 或 cache/worktree adapter 时读取。
- `references/workflow-integration.md`：workflow-runtime 作为高级 facade 消费 foundation 时读取。
- `references/readonly-ref-analysis.md`：generic commit range / branch matrix analysis 需要只读 worktree scan 或 cache 时读取。

## 禁止行为

- 不得新增 task-wizard 第 7 个菜单项。
- 不得改变 wuyong-task-wizard 是唯一公开任务入口。
- 不得恢复 old Supervisor runtime scheduler、broker runtime scheduler、bridge runtime scheduler 或 old worktree runtime scheduler。
- 不得提供 tmux worker pool、browser control plane、HTTP server 或 OS worker control plane。
- 不得伪造 subagent evidence。
- worker agents 不 commit、不 push，force push 永远禁止。
- 不得把 raw evidence 写入 codex_context 或 Markdown-only context。
- 不得默认启用 external-agent-driver-gated。
- 不得 auto merge worktree patches。
- 不得把 cache result 声称为 verified completion。
- 不得默认执行 AI-generated arbitrary script。

## 交付与验证

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/scripts/self-test.sh
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
```

完成声明必须包含实际运行过的命令和结果；未运行的验证只能写 unverified。
