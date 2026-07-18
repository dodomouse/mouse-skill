---
name: wuyong-task-wizard
description: 唯一公开任务入口：无菜单完成指令分析，默认由 Codex 原生能力连续执行，按风险启用确认、workflow 与可选 provider。
---

# wuyong-task-wizard

`wuyong-task-wizard` 是 Wuyong Skill Cluster 的唯一公开任务入口。用户直接描述任务；所有用户可见输出默认使用简体中文。内部 module 按 route 和 phase lazy-load。

## 公开入口与 Modifier

```text
$wuyong-task-wizard <task>
$wuyong-task-wizard $wuyong-workflow-runtime <task>
$wuyong-task-wizard $wuyong-habit-ultra <task>
$wuyong-task-wizard $wuyong-loop-task <task>
```

只有一个 public entry；三个显式 modifier 分别表示 Managed Workflow、Ultra profile 与 bounded loop。direct modifier call 归一化到 combined call，不创建独立 lifecycle。

- public menu removed；`public_menu_count: 0`；菜单状态为 `not_applicable_menu_removed`。
- Instruction Analysis 记录 `selected_route_source`，不再记录用户菜单分支。
- `healthcheck|bugfix|code-analysis|small-task|large-playdown|takeover` 是内部 route templates。
- scaffold、commit、push、PR、publish 是 explicit optional gate，不是菜单。
- 用户明确要求 commit 或 push 时，原始指令就是相应授权；不重复询问。force push 始终禁止。
- `-s|--supervisor` 仅 parse-compatible，返回 `blocked-control-plane-removed` 后回退普通 route。

## 版本历史与架构叙事

版本历史与架构叙事见 `../README.md` 和 `../WUYONG_SKILL_CLUSTER.md`。本文件只保留当前执行合同。

## Instruction Analysis / 指令分析

解析目标、范围、目标仓库、交付物、显式 modifier、读写意图、风险信号和真正缺失的决策。多个独立目标可拆为轻量 slices；多个合理实现不等于必须询问用户。

以下工程动词视为当前目标仓库内的读取、修改、必要测试和本地验证授权：`修改|修复|实现|开发|重构|优化|更新|删除冗余代码|补充测试|改造`。授权不包含仓库外写入、生产操作、凭据、不可逆迁移、付费服务、commit、push、PR 或 publish，除非用户明确提出相应动作。

普通任务使用轻量内部 slice：

```yaml
goal:
scope:
allowed_root:
done_when:
verification:
high_risk_actions:
```

完整 `allowed_files`、change budget、runtime observation、artifact manifest、lease、queue 和 evidence ledger 仅用于 Managed Workflow、持久化恢复或高风险任务。

## 方法选择：Native Codex 默认

```yaml
default_method_provider: native-codex
external_method_provider_policy: explicit-or-opt-in
superpowers_default_enabled: false
superpowers_required: false
```

- 调试、计划、实现、测试设计、review 与 verification 默认由 Codex 原生能力和 Wuyong 原生 gate 完成。
- 默认不生成 Superpowers `MethodInvocation`，不加载 `wuyong-external-capability-adapter`，不检查 provider catalog/trust，也不把 `superpowers` 放入 `required_route_skills`。
- 任务是 bugfix、重构、大任务或复杂任务，不能单独触发外部 provider。
- 只有用户明确写出“使用 Superpowers”、调用具体 `superpowers:*` skill、设置 `superpowers_enabled=true`，或旧 modifier 明确选择 Superpowers 时，才加载 adapter 并做 trust verification。
- provider 不可用时默认给出简短说明并回退 native Codex；只有“必须使用 Superpowers，否则不要继续”才允许阻断。
- 新调用写 provider-neutral schema v2；旧 schema v1 仍可读取。provider output 只是 evidence input，不能取得 Verification Gate、Git、路径、网络、凭据或发布权限。

## Direct Execution：默认路径

适用于只读分析、healthcheck、单 bug、小功能、单模块/文档修改、普通测试补充，以及依赖清楚的中等任务：

```text
Instruction Analysis → 直接调查 → 修改 → 验证 → 输出结果
```

Direct Execution：

- 不要求 Workflow Admission，不加载 `wuyong-workflow-runtime`；
- 不创建 workflow runtime artifact；
- 不强制 6 位任务编号、`codex_context`、`codex_artifact`、Closeout Sync Report 或 final output artifact copy；
- Policy Decision 可内部记录为 `allow / explicit-user-engineering-request / current-repository-only`，只有 `needs_user_decision|block` 才展示；
- 默认连续执行，不逐阶段询问设计、普通文件修改、加测试、运行测试或继续下一阶段。

## Managed Workflow：按需路径

仅在以下情况启用：

- 用户显式调用 `$wuyong-workflow-runtime` 或 `$wuyong-loop-task`；
- 多阶段长任务、多个需要协调的独立 work units；
- 需要跨会话持久化、已有 workflow resume/takeover；
- 需要 bounded recovery、lease、queue 或完整 evidence ledger。

Managed Workflow 才运行 Workflow Admission / Control，并可创建 project-local runtime artifact。`wuyong-workflow-runtime` 只控制当前 active slice，`wuyong-task-playdown` 只处理依赖与 waves；两者都不拥有完成权限。

## 风险驱动 Policy Decision

普通 repo-scoped 工程请求可隐式 `allow`。只在以下边界询问或阻断：

- 用户未授权的 commit、push、PR、publish；force push 永久 block；
- 仓库根之外写入、系统级配置、凭据或 secret；
- 生产环境、不可逆迁移、大规模用户数据删除；
- 付费或明显产生成本的外部服务；
- 无法确认目标仓库/分支，或存在无法由技术判断解决的业务冲突；
- 明显超范围的破坏性修改。

提问遵循最小问题原则；其余细节采用仓库约定并记录假设后继续。

## 原生工程规则

### Bugfix

稳定复现 → 收集证据 → 定位根因 → 最小安全修复 → 回归测试 → 相关验证 → 影响检查。已稳定复现、协议/算法/状态机等适合 TDD；不机械强制所有 bug 执行完整 RED/GREEN/REFACTOR。

### TDD

协议解析、算法、数据转换、状态机、版本兼容、稳定缺陷和复杂边界优先 TDD。UI 视觉、探索原型、构建配置、文档、临时诊断、硬件集成或没有可行单测入口时不强制严格 TDD，但仍要有有效验证。

简单任务只需轻量 Test Oracle：

```yaml
acceptance:
regression:
verification_command:
```

复杂协议、迁移、安全、状态机才使用完整 Test Oracle Contract。行为代码使用 `<IMPLEMENTATION_ROOT>/test` 的 Test Co-change Gate；waiver 只能标记 `waived_by_user`。

### Review

跨模块重构、公共接口、协议/持久化格式、并发/资源生命周期/安全、大 diff、发布/合并准备或用户明确要求时，强制独立 review。普通小改动可由实施者做 scoped impact review，不因流程形式阻断。

## Resume / Recovery / 恢复与承接

六位任务号、已有 workflow state、takeover 或 bounded loop 先进入 task-context resume/preflight，恢复 active slice、Path Boundary、Policy Decision、evidence links 与 lease。只有这些路径要求持久化；普通新任务不分配任务号。

Managed roots 为：

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

raw log、trace、截图、视频、JSON dump 和二进制只进 ARTIFACT_ROOT；CONTEXT_ROOT 只放摘要、manifest、handoff 与 links。Direct Execution 不因未创建这些目录而阻断最终回复。

## Habit 与 Delegation

canonical `wuyong-habit` 是 profile authority。显式 Ultra 声明 target 8，effective 由 ready work units、host capacity、冲突、风险和验证能力限制为 0..8。只有真实 delegation 才能声称 agent used；证据需包含 `runtime_agent_id` 或 `spawn_call_id`。不能 spawn 时记录 Downshift Record，不用 role-play 伪造。

显式 habit profile 使用事件驱动 `continuous_refill`。任一 agent 完成、失败、关闭、取消或 cleanup 进入终态时，立即释放 slot、重扫 ready queue 并补位，不等待其他 agent 或整个 wave；`stale` 必须先确认 cleanup / reattach，不能直接释放 slot。ready independent work 未耗尽且无允许降档原因时，active 数必须回到 effective target；优先用 `followup_task` 复用已结束的 idle agent thread，复用不可用时再用 `spawn_agent`。每次派发必须绑定唯一、宿主可核验的 `assignment_id`，并在 active/inflight ledger 中登记；同一线程只允许串行复用。若宿主无真实委派能力则记录 `host_capability_required`，并以 `no_refill_requires_downshift_record` 保持降档可审计。

execution、resume、resume-preflight、re-entry 与 takeover 阶段还必须通过 Full Load Gate。门禁必须消费受信 Codex host observer 返回的 capacity/inventory checkpoint，精确核验 planner capacity、当前 task/run/slice/Slice Contract/lease ownership、live assignment/runtime/work unit、唯一且非负 epoch 的 dispatch ACK、checkpoint nonce、单调递增 inventory watermark 与 terminal→replacement ACK→post-dispatch inventory 序列；任一项缺失、过期或不一致都 fail closed。无效/重复 inventory 不得继续派发；普通有效 deficit 才进入 `refill_pending`，未解析 `stale` 只允许 cleanup/reattach 与库存刷新。不能用已完成 agent、计划、调用方自报容量/计数或未确认的 dispatch request 冒充 live 槽位。仓库的 runtime foundation 只生成 delegation contract，不是 Codex host observer；宿主未提供可信 connector 时必须返回 `host_capability_required`。该门禁只证明宿主可观察调度检查点达到 effective target；若宿主不证明原子终态切换或 hot standby，`physical_always_full_guaranteed=false`。

宿主支持模型路由时，复杂协调、集成与独立验证优先 `gpt-5.6`，轻量只读扫描可选 `gpt-5.6-terra`。这是调度偏好，不是 agent evidence；模型不可用或路由延迟不得阻塞本可立即执行的补位。

## Verification Gate 与完成权限

`completion_authority: Verification Gate`。

- 未实际运行验证命令，不得声称通过。
- 未检查输出和 exit code，不得声称完成。
- 无法验证时明确写 `unverified|partial|blocked`。
- 有 diff 时做与风险相称的 Change Impact Review；安全敏感 diff 触发 Security Review。
- cache、计划、AI 自评、provider/worker result 或 checklist 都不等于验证证据。

## 默认用户输出

普通任务只输出：

```text
结果
主要修改
验证结果
剩余风险（仅存在时）
```

Managed Workflow 可在内部保存 JSON ledger，但不向用户倾倒控制平面 YAML。长任务约每 30 秒给出简短进度。

## 按需读取

- `references/routing-matrix.md`：Direct/Managed route 与 provider 选择。
- `references/internal-skill-coverage.md`：native modules 和 lazy-load 边界。
- `internal-modules/wuyong-external-capability-adapter/`：仅显式 external provider 选择时读取。
- `../external-projects/wuyong-external-capabilities.json`：仅 provider 检测、显式安装或兼容性审计时读取。
- task-context、workflow runtime、playdown、closeout：仅持久化/恢复/复杂 workflow 时读取。

## 验证

```bash
python3 scripts/run_route_engine_selftest.py
python3 test/test_external_method_adapter.py
python3 test/test_superpowers_route_contract.py
python3 test/test_superpowers_bridge_contract.py
python3 scripts/run_forced_workflow_semantics_selftest.py
python3 scripts/run_routing_consistency_selftest.py
```
