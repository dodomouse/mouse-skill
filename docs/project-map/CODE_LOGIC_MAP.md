# 代码逻辑地图

本地图描述当前稳定的执行、授权、持久化和验证流。字段级合同以对应 schema、脚本与测试为准。

## 主生命周期

```mermaid
flowchart LR
    R[用户请求] --> I[Instruction Analysis]
    I --> K[Risk Classification]
    K --> A[Authorization Boundary]
    A --> S[Scope Lock for writes]
    S --> D{Managed runtime needed?}
    D -->|no| N[Native Direct Execution]
    D -->|yes| M[Workflow Admission]
    M -->|control-only| Z[zero-persistence no-op]
    M -->|blocked| B[blocked + zero write]
    M -->|admitted| W[Workflow Runtime]
    W --> C[Task Context]
    W --> P[Artifact Provenance]
    N --> V[Verification Gate]
    W --> V
    Z --> F[Final Reporting]
    B --> F
    V --> F
```

Wizard 只承担 Instruction Analysis、Risk Classification、Authorization Boundary、Optional
Runtime Admission、Verification Gate、Final Reporting。模型原生完成普通理解、计划、实现、
调试和轻量自检。

## Direct Execution

默认路径：

```text
理解目标 -> 建立最小写入边界 -> 原生执行 -> 真实验证 -> 简短报告
```

不创建 task id、`codex_context`、`codex_artifact`、runtime ledger、worktree 或完整计划；不加载
Workflow Runtime、Task Context、Habit、Correction 或 Knowledge Module。普通 direct route
的启动 references、runtime modules 和 runtime artifacts 均为 0。只有 Scope Lock 与必要
Verification 是写任务的必经确定性层。

## Scope Lock

首次写入前，从真实 Git `-z` 状态建立 same-session Scope Session，记录 HEAD、Dirty Patch、
expected paths/roots、`no_touch` 与业务 scope contract。实际写入后以真实 diff 复算：

- 保护任务前 Dirty File；
- 区分 path allowed 与 task in scope；
- 检查 ignored、rename、未授权 expansion 与同文件夹带修改；
- 将每个 Changed File 映射到 Acceptance；
- 只接受绑定当前仓库、任务和 Session 的授权 receipt；
- force push 永久禁止。

Scope Lock 保持独立确定性实现，不并入模型判断或普通 Policy 文案。
same-session late `authorize-expansion` 只复验 bound HEAD、case semantics 与单个 target 的
index/worktree/untracked/ignored 状态，dirty 时只 fingerprint 该 target；已登记 expansion 的
`authorize-path` 复用该 bounded proof。初始路径授权以及 `audit-diff`/final audit 仍走 full-repository
`calculate_actual_diff`，继续检查 Dirty Patch、rename、ignored、`no_touch`、claim 与 Acceptance。
persisted expansion/path authorization 允许授权后的预期内容变化；final audit 不把 late-auth
写前 fingerprint 当作完成证据，也不重新运行事后补授权判断。

## Policy

`wuyong-policy-enforcer` 统一处理 path、shell、git、browser、knowledge/context write、
credential、production、irreversible operation、publish 与 external cost，输出
`allow|block|needs_user_decision`。未授权 commit/push/publish、仓库外写入、生产 mutation、
credential 越界和不可逆迁移均在执行前阻断。Policy 不能替代 Scope Lock 或 Verification。
所有 file/root CLI JSON 都走 untrusted 入口，confirmation/source/status/normalized action 不能自授权。
宿主只在同一可信进程内通过 `AuthorizationContext` 传递 canonical action、authorization source 和
user-instruction SHA-256；decision envelope 回传该 digest 供审计。destructive shell 还要求
command targets、request targets 与 Host `destructive_target_paths` 精确同集，并要求每个 target
位于 `destructive_scope_paths`；broad/unknown/mismatch 或缺失可信绑定固定 block，可判定的 scoped
destructive 在未获 Host 授权时为 `needs_user_decision`，exact-bound allow 仍保持
`safe_command=false`。没有外部 signer 时不提供跨进程授权入口。
旧 command guard lifecycle/facade 已删除；命令观察 adapter 只提供输入证据，不能另行决定授权、
closeout 或 publish。

## Managed Workflow Admission

只在用户显式要求 workflow/bounded recovery/persistence、需要跨会话恢复，或存在多个真实
独立且需协调的 work units 时 admission。保留预算：

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
```

`control-only` 是成功零写；`blocked|route-not-ok` 是失败零写。只有
`contract-required|full-runtime` 且 `task_persistence_required=true` 时初始化项目级状态。

Workflow Runtime 只管理 persistence、bounded recovery、host-agent adapter、path conflict、
work-unit state、evidence ledger、snapshot binding 与 unknown-outcome reconciliation。work
unit 校验 dependencies、allowed paths、acceptance、verification、ownership 和 budget。共享写
路径串行；宿主没有 delegation 时回退单 Agent；worker 不 commit/push，其结果不是完成证据。
contract 与 work-unit path 只接受仓库相对 POSIX 路径。state 更新锁固定为
`workflow-state.json.update.lock`，校验 path/descriptor identity、reparse、regular-file、single-link
及 POSIX owner/mode，并以 30 秒有界非阻塞重试失败关闭。Worker result 通过 descriptor-bound
read 摄取；assignment/result 显式状态迁移禁止 terminal 后重开或覆盖，`partial` 只允许同一
identity 继续推进到一个最终结果，仍不具完成权。

## Snapshot 与 Resume

admitted workflow 将唯一 current snapshot 写入：

```text
codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md
```

Task Context 使用 exclusive create 或 revision + full Markdown digest CAS，并通过 lease 或等价
保护限制并发 writer。snapshot 与 canonical workflow state 绑定 project/task/route/slice/
workflow/run/state path/state digest。current v4 的顶层 `snapshot.route` 必须与
`managed_workflow.route_id` 相等；该交叉不变量同时由保存、Markdown 解析和 Resume
validator fail closed 校验，不能用自洽重算的 snapshot checksum 绕过。失败保留旧 snapshot。

checkpoint admission 直接消费 Wizard 的 current managed route：`execution_mode` 与
workflow/persistence/artifact 三个门槛确定执行模式，nested `policy_decision` 是唯一授权副本，
`required_route_skills` 绑定 Workflow Runtime，布尔 `can_write_by_default` 决定是否还需
`test_oracle_contract`。旧 `execution_decision`、`required_contract_fields`、
`workflow_control_gate_status` 和顶层 authorization 副本不再是准入条件；完整工作边界由
admission v2 的 canonical required/missing boundaries 校验，route/decision/admission 仍通过
domain-separated digest、进程内 receipt 与 CAS 逐层绑定。

POSIX 使用 anchored descriptor、`O_NOFOLLOW`、flock 与 inode revalidation；Windows 使用
verified-parent handles、reparse rejection、named mutex 与 handle-based atomic replace。
缺少安全原语时 fail closed。Resume 只读校验 snapshot、state、binding、CAS metadata 与
workspace drift，再回到 Wizard；不产生写权限或第二套状态机。

恢复默认只加载 minimal bootstrap：raw evidence 只按 link 取用、额外上下文按需加载、完整
history 和全部 Skill 文档均不默认加载。

旧 `TASK_CONTEXT_ROOT/shared-memory` 的 JSONL、dedupe 与 HOT/WARM/COLD 投影不再初始化或召回；
canonical snapshot/resume links 由 Task Context 持有，manifest/claim/source integrity 由 Artifact
Provenance 持有，不保留第二套 context index、state machine 或 dedicated runner。

## Artifact 与 Knowledge

Artifact Provenance 在 admitted Managed Workflow 或显式 material proposal 时启用：

```text
raw log/trace/screenshot/video/JSON/binary -> ARTIFACT_ROOT
summary/manifest/handoff/links             -> CONTEXT_ROOT
```

它只接受 canonical repo/context/artifact roots 下的仓库相对 POSIX 安全路径；从同一 anchored
read 校验 path/size/object/ancestor identity、artifact SHA-256、trace metadata 与 manifest
闭包。claim 使用 `evidence_refs` 绑定 manifest id/path/size/SHA，knowledge proposal 的
`source_links` 绑定同一 manifest digest。真实 bytes 的确定性 secret scan 不能由调用方自报
redacted 绕过；仓库当前没有 restricted-evidence platform adapter，因此 restricted 输入固定
fail closed。knowledge 只可作为带 material rationale 的 `verified|assumption|not_knowledge`
proposal；普通任务不自动沉淀。Correction 仅在用户明确纠错、同一错误重复、稳定项目 gotcha
或显式要求时生成 proposal，不能把一次失败升级为长期规则。

## Verification Gate

Gate 发现项目原生 test/lint/typecheck/build，记录命令、完整 exit code、output captured/
truncated、oracle type/status、source/test mapping、Acceptance/Changed File mapping 与 scope
compliance。状态只允许：

```text
pass | partial | blocked | unverified | waived_by_user
```

exit code 0 但无 oracle、output truncated、缺失 Acceptance mapping 或 scope review fail 均不得
`pass`；waiver 也不得伪装为 pass。public API、protocol、persistence format、security、
authentication、authorization、concurrency、resource lifecycle、state machine、data migration、
broad cross-module refactor、release/merge readiness 或用户显式要求时，使用 fixed-diff
fresh-minimal 独立 review。高风险路径必须由注册的进程内 `HostReviewVerifier` 校验非序列化 host
receipt，并 fail closed 绑定不同的 reviewer/implementer identity、Git/task diff、Scope session、
fresh-minimal context 与 reviewer-owned evidence；缺失或矛盾时为 `inconclusive` 且不得完成。
普通低风险未提供 provenance 时为 `not_required`，不启动 reviewer 或持久化层。

所有 completion PASS 还必须由宿主签发不可序列化的 route-admission capability，绑定
`primary_route_id`、review policy version/digest、matched triggers、instruction digest 与
normalization sources，以及 canonical repository identity/root、task identity、Scope Session 与
完整 Verification contract digest。capability 持有随机 nonce，并在校验尝试时先消费；序列化
输入中的 `required=false`、字段省略或伪造 receipt 均不能降级，纯 JSON CLI 因没有 Host
registry/capability 只能返回 `unverified`。同一 capability 重用，或跨 repository/task/scope/
session/route/policy/instruction replay 均 fail closed。

注册的 `wuyong-verification-gate` 持有唯一 completion contract；未注册的 `internal-runtime/
verification` 与 `internal-runtime/test-evidence` 仅执行 schema、mapping 和 evidence 计算，不另建
route、review lifecycle 或第二个 PASS 判定层。
Managed admission v2 直接进入 `workflow_orchestrator.py` 与 `autonomous_loop.py`；不再经过旧
dispatcher 的 initialize/attempt/result facade。HMAC、预算、deadline、state seal、usage、
reconciliation 和 Verification 约束由这些 canonical runtime 与 Verification Gate suites 覆盖。
根级 Verification self-test 含 10 秒 wall-clock shared-deadline 回归，在 `run_all_checks` 中标记为
`parallel_safe=false` 并形成前后调度屏障；这隔离资源竞争假失败，不放宽 deadline 或 containment。
根级 behavior suite 对整个 quick 聚合使用 900 秒 outer containment，以容纳“并行前段 → 独占 Verification → 并行后段”三阶段；内部单项 child timeout 仍为 300 秒，Verification 自身 deadline 与 PASS oracle 均不放宽。
Check Version behavior wrapper 对完整的 20 项 Git 关系回归使用 360 秒 outer containment；真实 Windows 运行约 213 秒，内部命令 timeout、只读边界、状态聚合和失败 oracle 不变。

## 地图与外部资料

Code Map 对源码结构、route、component、dependency、test candidate 做可复算图谱，并要求前端
page/component 具有非空 evidence refs 与闭包引用；Business Map 对页面/控件/业务语义/导航与
manual testcase mappings、source registry、claim/source、adoption/no-vendor 做治理。External
Intake 复用 canonical source/claim linter，空 claims、review-required adoption、类型绕过和 vendor
token 变体均 fail closed。两者的静态候选不是完成证据；外部资料不可访问、来源不足或 adoption
需 review 时保持 review-required/未验证。领域自然语言触发由 route engine 的复合谓词决定，
普通 Direct 任务不会加载两者。

## Registry、安装与生成

```text
wuyong-skill-versions.md -> discoverable installer inputs
internal-modules/registry.json -> lazy route inputs
component capability metadata -> generated registry projections
```

生成脚本只投影事实，不反向发明版本、数量或路径。安装器仅安装 5 个 discoverable Skill；
被删除 alias 只在集中 legacy normalization 数据中转换，不加载旧目录或增加生命周期。

## 失败语义

- 范围/权限不足：执行前 `block|needs_user_decision`。
- CAS、lease、identity、symlink/reparse 或绑定冲突：fail closed，旧状态保留。
- unknown outcome：先 reconcile process/result/artifact identity，不能盲目重试。
- 同 failure fingerprint 3 次或 2 次无进展：停止循环并重新评估。
- 验证不完整：`partial|blocked|unverified|waived_by_user`，不能宣称 pass。
- commit/push/publish 只按当前用户授权；本仓维护落在 `main`，永不 force push、永不建 PR。

## 更新触发器

执行链、状态机、数据流、授权边界、持久化、恢复、并发、失败语义、Verification 或发布规则
发生变化时，同一提交更新本文件和 `CHANGELOG.md`。
