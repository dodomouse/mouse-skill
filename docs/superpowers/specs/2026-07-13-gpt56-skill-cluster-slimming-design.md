---
summary: GPT-5.6 下 Wuyong Skill Cluster 的公开入口、强制 workflow 控制、固定 test 根、loop facade 与 Ultra 8-agent 契约设计。
read_when:
  - 实施 GPT-5.6 skill cluster 瘦身
  - 修改 wizard 与 workflow-runtime 的强制控制关系
  - 修改 test root、loop-task 或 habit-ultra 并发语义
---

# GPT-5.6 Skill Cluster 瘦身与编排契约设计

## 文档状态

- 日期：2026-07-13
- 状态：设计已获用户确认，等待书面 spec 复核
- 适用仓库：`D:\workspace\mouse-skill`
- 设计范围：8 个 discoverable `wuyong-*` skills 的公开性、触发、编排、测试根、loop 与 Ultra 并发语义
- 实施状态：未开始
- Git 状态：未授权 commit / push
- 依据：`codex_context/mouse-skill/tasks/task-gpt56-skill-audit/gpt-5.6-skill-audit.md`

## 1. 目标

本设计在保留吴勇现有执行纪律的前提下，减少 GPT-5.6 在普通任务中承受的重复 prompt、状态块、route packet 和 artifact 开销，同时保留以下强约束：

1. `wuyong-task-wizard` 是唯一公共任务入口。
2. 每个可执行 wizard route 必须经过 `wuyong-workflow-runtime` 的确定性控制判断。
3. `<IMPLEMENTATION_ROOT>/test` 始终是固定测试治理根和默认测试根。
4. Loop 保留明确、可发现、可记忆的显式调用方式。
5. `wuyong-habit-ultra` 保持公开可发现，并固定表达 8-agent 并发目标。
6. Policy、路径边界、真实 agent evidence、Verification Gate、禁止 worker commit/push 等安全规则不得因瘦身而弱化。

衡量成功的核心指标不是减少 skill 数量本身，而是：普通任务少加载、复杂任务不丢能力、显式并发意图不会静默降级、兼容调用不会突然失效。

## 2. 非目标

本设计不做以下事情：

- 不恢复 Supervisor、broker、bridge、tmux worker pool、HTTP server 或 browser control plane。
- 不允许 worker agent commit、push 或 force push。
- 不让 route packet、worker result、cache、loop stop 或 confirmed finding 替代 Verification Gate。
- 不在一个实施 slice 中重构全部 34 个 internal modules。
- 不删除 `wuyong-loop-task` 或 `wuyong-habit-ultra` 的显式调用兼容性。
- 不迁移或删除工程已有的 `tests/`、`src/test/`、colocated tests 或 inline tests。
- 不把 GPT-5.6 的原生 `ultra` reasoning 名称与本仓库的 8-agent profile 混为同一个字段。

## 3. 已确认的公开层决策

| Skill | 目标状态 | 核心职责 |
| --- | --- | --- |
| `wuyong-task-wizard` | 保留并大幅瘦身 | 唯一任务入口、Instruction Analysis、策略边界、恢复、验收 facade |
| `wuyong-code-map` | 保留并瘦身 | 确定性代码图谱、影响查询、freshness、evidence |
| `wuyong-business-map` | 保留并瘦身 | source/claim/ontology/graph 治理 |
| `wuyong-check-version` | 保留并瘦身 | 本地安装事实、只读 upstream 检查、ahead/diverged/behind 判定 |
| `wuyong-workflow-runtime` | 取消公共任务入口；wizard 内强制控制 | admission/control、复杂 workflow contract、waves、loop、evidence handoff |
| `wuyong-optimize-test` | 保留为显式能力和内部 Test Co-change Gate | 固定 `test/` 治理根、source-test mapping、regression/negative evidence |
| `wuyong-loop-task` | 保留公开可发现的显式 modifier | loop intake/contract facade；底层复用 workflow loop engine |
| `wuyong-habit-ultra` | 保留公开可发现的显式 modifier | 固定表达并维护 8-agent pool target |

## 4. 公开入口与可发现 modifier 的统一语义

当前 `public_entry`、discoverable、direct activation 和 compatibility entry 容易被混用。目标元数据分为四个正交字段：

```yaml
public_entry: true | false
discoverable: true | false
public_modifier: true | false
direct_activation:
  allowed: true | false
  normalization_target: task-wizard | task-wizard+route_modifier | task-wizard+habit_profile
```

规则如下：

- 只有 `wuyong-task-wizard` 使用 `public_entry=true`。
- `wuyong-loop-task`、`wuyong-habit-ultra`、`wuyong-workflow-runtime` 可以 `discoverable=true`、`public_modifier=true`、`direct_activation.allowed=true`。
- modifier 被单独调用时，必须规范化回 wizard，而不是建立第二套任务生命周期。
- `wuyong-code-map`、`wuyong-business-map`、`wuyong-check-version` 保持 discoverable domain capability；执行状态变更仍服从 wizard/Policy/Verification 边界。

8 个 discoverable skills 的目标元数据固定为：

| Skill | public_entry | discoverable | public_modifier | direct_activation | normalization_target |
| --- | --- | --- | --- | --- | --- |
| `wuyong-task-wizard` | true | true | false | allowed | `task-wizard` |
| `wuyong-code-map` | false | true | false | allowed | `task-wizard+route_modifier=code-map` |
| `wuyong-business-map` | false | true | false | allowed | `task-wizard+route_modifier=business-map` |
| `wuyong-check-version` | false | true | false | allowed | `task-wizard+route_modifier=check-version` |
| `wuyong-workflow-runtime` | false | true | true | allowed | `task-wizard+route_modifier=workflow-runtime` |
| `wuyong-optimize-test` | false | true | true | allowed | `task-wizard+route_modifier=test-cochange` |
| `wuyong-loop-task` | false | true | true | allowed | `task-wizard+route_modifier=bounded-loop` |
| `wuyong-habit-ultra` | false | true | true | allowed | `task-wizard+habit_profile=ultra` |

该元数据不能直接写入现有 capability JSON。实施必须先修改 `schemas/wuyong-skill-capability.schema.json`、`docs/skill-capability-metadata.md`、validator、sync/build 脚本和 schema selftests，再更新各 skill capability；现有 schema 的 `additionalProperties: false` 仍然保留。`direct_activation` 的语义从“standalone helper”扩展为“允许显式调用，并按 normalization target 进入唯一 wizard lifecycle”。

推荐调用：

```text
$wuyong-task-wizard <任务>
$wuyong-task-wizard $wuyong-workflow-runtime <复杂编排任务>
$wuyong-task-wizard $wuyong-loop-task <长期循环任务>
$wuyong-task-wizard $wuyong-habit-ultra <高并发任务>
```

兼容调用继续接受：

```text
$wuyong-workflow-runtime <任务>
$wuyong-loop-task <任务>
$wuyong-habit-ultra <任务>
```

所有兼容调用先生成 normalization record，再进入同一个 wizard lifecycle。

## 5. 总体架构

```text
用户指令
   ↓
Task Wizard：解析意图、风险、边界与 modifier
   ↓（所有 executable route 强制）
Workflow Admission / Control
   ├─ control-only ─────────────→ 直接执行受控单 slice
   ├─ contract-required ────────→ Workflow Runtime Contract + delegation decision
   └─ full-runtime ─────────────→ loop/resume/multi-wave/finding verification
                                      ↓
Canonical Habit Planner（lite / full / ultra；Ultra target 8）
                                      ↓
Runtime Foundation / Host Agents / Runtime Execution
                                      ↓
Evidence Index → Verification Decision → 可选 Review/Knowledge/Persistence
```

该结构把“workflow 强制使用”定义为强制经过控制判断，而不是强制每个任务创建完整 workflow 状态树。

## 6. Task Wizard 瘦身设计

Wizard 保留以下不可替代职责：

- 解析用户原始指令和显式 modifier。
- 判断 read-only/write/resume/publish/sensitive/network/git/knowledge 风险。
- 建立最小 Slice Contract 和 allowed/no-touch 边界。
- 强制调用 Workflow Admission / Control。
- 将可执行 work units 交给 canonical habit planner。
- 在完成声明前调用统一 Verification Gate。
- 对六位任务、checkpoint 和长任务提供恢复入口。

Wizard 默认不再展开以下全量状态块：

- 完整 route packet。
- 完整 active skill ledger。
- 每次任务的全量 finding/evidence/conflict matrix。
- 普通只读任务的 knowledge proposal。
- 普通单 slice 的全量 playdown pipeline。
- 未触发 runtime execution 时的 runtime/foundation 细节。

用户可见默认输出收敛为：

```yaml
instruction_summary:
route:
workflow_control_decision:
current_slice:
delegation_summary:
verification_decision:
result_or_next_decision:
```

复杂任务、resume、publish 和 high-risk route 才展开详细 ledger。

## 7. Workflow Runtime：强制薄控制、条件重编排

### 7.1 三档控制结果

每个 executable wizard route 都必须产生一个 `workflow_control_decision`：

```yaml
workflow_control_decision:
  status: control-only | contract-required | full-runtime | blocked
  reason:
  boundary_status:
  materialized_work_unit_count:
  compile_required: true | false
  foundation_required: true | false
  artifact_persistence_required: true | false
  requested_habit_profile: lite | full | ultra | not-required
  resolved_habit_profile: lite | full | ultra | not-required
  habit_profile_authority: wuyong-habit
```

Workflow admission 只能提出 `requested_habit_profile`。`resolved_habit_profile` 必须由 canonical `wuyong-habit` 产生；workflow 不成为第二个 profile authority。

### 7.2 Route Matrix

| 场景 | 决策 | 持久化 |
| --- | --- | --- |
| blank startup / clarification / plan-only | 不属于 executable route | 不创建 workflow artifact |
| healthcheck | `control-only` | 记录命令与 Verification 摘要；不 init foundation |
| 普通只读单 scope 分析 | `control-only` | 只保留最终摘要 |
| 单文件小改动、单一串行验收 | `control-only` | 不创建完整 route packet；行为写入仍走 Test Co-change |
| takeover 单源只读事实重建 | `control-only` | 禁止自动进入写入阶段 |
| takeover 多源并行事实重建 | `contract-required` | contract；delegation 由独立 work units 决定 |
| 多个独立 work units、全仓分析、显式 workflow | `contract-required` | contract/wave；只有 delegation decision=spawn 才产生 agent packet |
| publish / commit / push / PR gate | `control-only` + Serial Critical Section | 单一 owner；不新建 implementation cohort |
| task-context resume，无 workflow state | 继承或重算 `control-only/contract-required` | 不因 resume 自动升级 full runtime |
| workflow-state resume / artifact repair | `full-runtime` | workflow audit、checkpoint、evidence index |
| bounded loop、multi-wave、finding-level verification | `full-runtime` | workflow state、checkpoint、evidence index |
| 缺路径、授权或 Verification boundary | `blocked` | 只写阻断摘要 |

### 7.3 强制边界

- 强制的是 admission/control 调用，不是强制 `compile-from-wizard`。
- `control-only` 不得生成 JSON/Markdown 两份 route packet，不得初始化 foundation。
- `contract-required` 和 `full-runtime` 才可 compile、run-dry、spawn 或持久化 workflow state。
- `contract-required` 不等于强制 delegation；spawn 仍要求至少两个无冲突 ready work units、host capability 和 Policy 允许。不能 spawn 时记录 delegation decision / Downshift，不把 contract 本身当 agent evidence。
- workflow admission 不得自动把普通任务升级为 Ultra。
- `wuyong-workflow-runtime` 被显式调用时属于 strong workflow intent，但 habit profile 仍由显式 Ultra 或实际并发需求决定。
- planner work unit 不得被猜测成 executable action；运行操作必须有显式 `action/target/params`。

### 7.4 保留的确定性能力

- allowed/no-touch/boundary validation。
- output path guard。
- contract/state/resume/checkpoint validation。
- host delegation packet 和真实 agent result intake。
- loop state、finding verification、evidence ledger 和 conflict matrix，但只在需要的 route 启用。
- Verification Gate 和禁止 auto commit/push/external driver 的策略。

## 8. 固定 `<IMPLEMENTATION_ROOT>/test` 的兼容设计

### 8.1 固定语义

`<IMPLEMENTATION_ROOT>/test` 必须继续作为固定目标存在，并承担：

- `test/test-manifest.json`
- `test-change-contract.json` 或其稳定链接
- source-test mapping
- regression/negative case 索引
- framework adapter 记录
- 默认新测试文件
- 可选的聚合 wrapper

因此 `canonical_test_root` 永远为 `test`，不会被自动发现结果替换。目录初始化只允许发生在行为写入/Test Co-change route 且 Policy Decision 允许写入时；blank、clarification、纯只读、docs-only 和 not-applicable route 不得为了满足治理规则创建 `test/`。已有 `test/` 可以只读检查。

`test-change-contract.json` 若使用稳定链接、symlink 或 Windows junction，解析后的真实路径仍必须位于 `IMPLEMENTATION_ROOT`；越界链接直接 blocked。

### 8.2 执行位置语义

固定治理根不再等同于唯一合法的测试执行位置。目标 manifest 增加：

```yaml
canonical_test_root: test
canonical_test_root_role: governance-and-default-test-root
execution_test_locations:
  - path: test
    kind: directory
    status: canonical
    source: fixed-policy
  - path: tests
    kind: directory
    status: confirmed
    source: project-config
  - path: src/test
    kind: directory
    status: confirmed
    source: build-config
colocated_test_patterns: []
inline_test_patterns: []
```

允许满足 Test Co-change Gate 的执行位置只有：

1. `test/**`；或
2. 由项目配置、构建配置、CI 配置或用户明确确认的 `execution_test_locations`；或
3. 已确认的 colocated/inline pattern。

纯启发式发现只能标记为 `detected`，最高为 `conditional-pending`，不能直接通过 Gate。所有测试仍必须位于 `IMPLEMENTATION_ROOT` 边界内，并有 source-test mapping、真实命令和 artifact evidence。

### 8.3 兼容策略

- 旧 manifest 缺少新字段时保持当前严格 `test/**` 语义。
- 不迁移、不删除已有 `tests/**` 或 `src/test/**`。
- 新项目默认把测试写入 `test/`。
- framework adapter 只登记路径和命令，不复制测试文件。
- wrapper 仅用于确有必要的聚合执行，不作为所有框架的默认方案。

## 9. Loop Task 调用与内化设计

`wuyong-loop-task` 长期保留为显式、可发现的薄 facade。规范调用：

```text
$wuyong-task-wizard $wuyong-loop-task <长期任务描述>
```

归一化结果：

```yaml
requested_skill: wuyong-loop-task
activation_source: explicit-skill
explicit_loop_intent: true
route_modifier: bounded-loop
workflow_pattern: loop-until-done-skeleton
loop_facade_status: active
workflow_runtime_required: true
```

Facade 保留：

- loop goal、discovery source、state policy、evaluator、budget、human checkpoint intake。
- 兼容 CLI：`validate-contract`、`init-state`、`plan-next`、`validate-worker-result`、`evaluate-iteration`、`status`。
- capability、trigger syntax、registry 和 selftest。

底层不重复实现 orchestrator。状态推进统一委托 workflow runtime 的 loop primitives：initialize、plan、delegate、ingest、evaluate、status、synthesize。Generator 永远不能自评 done；loop stop 也不能替代 Verification Gate。

### 9.1 Facade Adapter Contract

| Facade CLI | Workflow primitive | 状态映射 | Artifact / 幂等规则 |
| --- | --- | --- | --- |
| `validate-contract` | compiler/orchestrator `validate-contract` | pass/blocked | 只读；不创建 state |
| `init-state` | `initialize-loop` | initialized/blocked | 固定写 workflow artifact root；`loop_id` 幂等 |
| `plan-next` | `plan-next-iteration` | planned/max_iterations/blocked | `loop_id + iteration_index` 为稳定键 |
| `validate-worker-result` | result schema/boundary validate-only | pass/invalid | 不 ingest、不改变 state |
| `evaluate-iteration` | `ingest-loop-result` → `evaluate-loop-iteration` | continue/stop/blocked/unverified/max_iterations | `loop_id + iteration_id + result_sha256` 幂等；同 ID 异内容为 conflict |
| `status` | `loop-status` + `next-action` | initialized/planned/waiting/continue/stop/blocked/unverified/max_iterations | 只读 context-safe summary |

Compatibility CLI 的输出路径改变时必须返回 `legacy_artifact_path` 与 `canonical_artifact_path`；adapter 不复制 raw result 到 Markdown context。错误枚举统一为 `invalid_contract`、`invalid_result`、`path_violation`、`id_conflict`、`missing_evaluator`、`missing_budget`、`missing_checkpoint_policy`、`verification_required`。

`human_checkpoint` 字段始终必填，但不是每一轮都必须人工暂停。允许：

- `every-iteration`：每轮人工确认。
- `risk-gated`：只读轮次可自动推进；写入、预算扩展、风险升级或 stop 决策必须暂停。
- `final-only`：仅完全只读、预算有界且初始授权明确的 loop 使用；最终 Verification 前暂停。

任何 mutating iteration 都不得使用 `final-only`。

## 10. Ultra 8-Agent 契约

### 10.1 公开性

`wuyong-habit-ultra` 保持：

```yaml
public_entry: false
discoverable: true
public_modifier: true
direct_activation:
  allowed: true
  normalization_target: wuyong-task-wizard + wuyong-habit/profile=ultra
```

它不维护第二套 planner，但不是准备删除的 legacy alias。

### 10.2 固定目标

每次显式 Ultra 都必须输出：

```yaml
habit_profile: ultra
declared_target_agent_count: 8
concurrent_pool_target: 8
continuous_refill_target: 8
target_expression_required: true
maintain_until_ready_work_exhausted: true
hard_floor_agent_count: null
effective_target_agent_count: <0..8>
spawn_batch_size: <本 wave 实际值>
target_shortfall: <8-effective_target_agent_count>
```

`agent_floor` 作为歧义兼容字段进入弃用期，不再作为计算或完成判定来源。标准 Ultra 同时活跃 agent pool 的目标和上限均为 8；跨 wave 的 agent 总数可以超过 8。

### 10.3 有界降级

```text
effective_target_agent_count = min(
  8,
  materialized_ready_work_units,
  conflict_free_runnable_width,
  host_capacity,
  rate_limit_slots,
  cpu_slots,
  memory_slots,
  task_agent_ceiling,
  policy_allowed_parallel_width,
  risk_allowed_parallel_width,
  serial_critical_section_allowed_width,
  verification_capacity
)
```

低于 8 时：

- 必须生成 Downshift Record。
- 必须显示 `from_target=8`、实际目标、原因和 refill 决策。
- 只要还有 ready independent work，agent 退出、post-wave、cleanup、critical-section exit 和 resume 后都必须重新尝试 refill。
- 不因低于 8 自动阻断整个任务；task completion 与 Ultra target satisfaction 分开判定。
- 不得为凑数制造无意义 work units，不得用 role-play 或重复 agent ID 冒充并发。

显式 Ultra 出现在 blank、clarification 或 plan-only 阶段时，只记录 `declared_target_agent_count=8`、`effective_target_agent_count=0`、`spawn_decision=no_spawn` 和 `downshift_record=not-applicable-non-executable`；不启动 refill，也不把非执行阶段误判为 target shortfall。进入 executable active slice 后才启用 Downshift / refill 义务。

```yaml
downshift_record:
  from_target: 8
  to_target:
  reasons: []
  host_delegation_capability:
  ready_work_unit_count:
  refill_attempted: true | false
  refill_decision: refill | no-refill | blocked
  evidence_requirement:
```

真实 agent evidence 仍要求唯一 `runtime_agent_id` 或 `spawn_call_id`。

## 11. 数据流和状态权威

目标单向数据流：

```text
Instruction Analysis
  → Policy/Boundary Decision
  → Workflow Control Decision
  → Work Units / Runtime Results
  → Evidence Index
  → Verification Decision
  → 可选 Review / Knowledge / Persistence
```

权威约束：

- Policy 只保留一个确定性 decision authority。
- Workflow 只负责控制、状态和 evidence handoff，不自评完成。
- Habit 只负责 profile、并发计划、refill 和 agent lifecycle，不自评完成。
- Test Co-change Gate 只贡献测试映射和 evidence，不自评整个任务完成。
- Verification 是唯一 completion decision authority。
- Knowledge 和 persistence 只能消费已形成的结果，不反向阻塞普通任务，除非 route 明确要求 audit/publish/resume。

## 12. 错误与降级处理

| 条件 | 结果 |
| --- | --- |
| executable route 没有 workflow control decision | contract violation；不得执行 |
| control-only route 创建完整 workflow/foundation artifacts | selftest failure |
| Ultra 实际 agent 少于 8 且无 Downshift Record | contract violation |
| host 不支持 delegation | 记录 host capability 和实际执行模式；不得伪造 Ultra evidence |
| 只有 1 个可运行 work unit | 可串行继续，但仍显示 target 8 和 Downshift Record |
| 非 `test/` 测试未被确认 | `conditional-pending` 或 fail，不计入 actual test updates |
| confirmed framework test 缺命令/evidence | `needs_verification` / `unverified` |
| loop 缺 evaluator、budget 或 human checkpoint | blocked |
| loop worker 自评 done | invalid worker result |
| Verification evidence 缺失 | completion decision 不能为 done |

## 13. 迁移顺序

实施必须拆为独立、可回滚 slices：

### Slice 1：元数据与语义统一

- 先更新 capability schema、metadata 文档、validator、sync/build 脚本和 schema selftests。
- 引入 `discoverable/public_modifier/normalization_target`。
- 引入 `declared_target_agent_count=8`，弃用歧义 `agent_floor`。
- 不改变实际 runtime 行为。
- 添加 metadata/schema/trigger compatibility tests。

### Slice 2：Workflow Admission / Control

- 提取无 artifact 的 deterministic control decision。
- 建立 route matrix。
- 让所有 executable wizard routes 强制调用。
- 保留 complex route 的 compile/run-dry 行为。

### Slice 3：Ultra Planner 与 Refill

- 固定同时活跃 pool target 8。
- 将 effective target 限定为 0..8。
- 强制 target shortfall、Downshift Record 和 refill lifecycle tests。

### Slice 4：Test Root Adapter

- 保留固定 `test/` 初始化和 manifest。
- 增加 confirmed execution locations / patterns schema。
- 修改 checker、record、case matrix 和 strict mode。
- 旧 manifest 保持严格兼容。

### Slice 5：Loop Facade 内化

- 保留显式 skill、capability、CLI 和 trigger。
- 将内部状态推进适配到 workflow loop primitives。
- 增加 canonical/compatibility 调用归一化测试。

### Slice 6：文档和 prompt 瘦身

- 将版本历史迁出活动 `SKILL.md`。
- 清理旧 menu/Supervisor/worker bus 活动语义。
- 简化 wizard 默认输出和普通任务持久化。
- 同步 README、WUYONG_SKILL_CLUSTER、routing、coverage、capability registry 和 release notes。

不得把以上六个 slices 合并成一次全仓重写。

## 14. 验证设计

### 14.1 Route Matrix

至少覆盖：

- blank/clarification → no executable workflow。
- 单文件 bugfix → `control-only` 且不创建 workflow artifact。
- 多模块分析 → `contract-required`。
- 显式 workflow → `contract-required` 或 `full-runtime`。
- loop → `full-runtime` + `loop-until-done-skeleton`。
- task-context resume without workflow state → 继承/重算 control decision。
- workflow-state resume → `full-runtime` + artifact audit。
- publish/commit/push → `control-only` + Serial Critical Section，不 spawn implementation cohort。
- 边界缺失 → blocked。

### 14.2 Ultra Matrix

- 8 ready units + capacity 8 → effective 8。
- 12 ready units + capacity 8 → effective 8，剩余进入后续 wave。
- 3 ready units + capacity 8 → effective 3 + Downshift。
- 8 ready units + capacity 3 → effective 3 + capacity Downshift。
- path conflict → serialization wave + Downshift。
- agent exit + remaining ready work → refill required。
- no remaining work → refill not required。
- blank/clarification + explicit Ultra → declared 8、effective 0、no refill、Downshift not applicable。
- Policy/risk/Serial Critical Section/task ceiling/rate limit 约束 → 对应 Downshift reason。
- role-only evidence → rejected。

### 14.3 Test Root Matrix

- `test/**` → canonical pass candidate。
- unconfirmed `tests/**` → conditional/fail。
- project-config confirmed `tests/**` → actual test update candidate。
- build-config confirmed `src/test/**` → actual test update candidate。
- confirmed Go/Rust colocated/inline pattern → actual test update candidate。
- 路径越过 implementation root → blocked。
- 缺 source mapping、verification command 或 artifact evidence → not pass。
- 旧 manifest → 保持严格 `test/**` 行为。

### 14.4 Loop Matrix

- canonical wizard + loop modifier 调用。
- direct compatibility loop 调用归一化。
- 缺 evaluator/budget/human checkpoint。
- worker self-grade rejection。
- max iterations。
- continue/stop/blocked/unverified 状态。
- stop 后仍需 Verification Gate。

### 14.5 回归命令族

实施计划必须为每个 slice选择与改动匹配的最小命令，并在最终集成时至少覆盖：

```powershell
py -3 scripts/run_forced_workflow_semantics_selftest.py
py -3 scripts/run_workflow_runtime_selftest.py
py -3 scripts/run_optimize_test_gate_selftest.py
py -3 scripts/run_habit_ultra_gate_selftest.py
py -3 scripts/run_habit_profile_resolution_selftest.py
.\wuyong-loop-task\scripts\self-test.ps1
py -3 scripts/run_trigger_eval_selftest.py
py -3 scripts/run_routing_consistency_selftest.py
py -3 scripts/wuyong_skill_versions.py verify
py -3 scripts/validate_skill_capabilities.py
py -3 scripts/build_skill_capability_registry.py --check
py -3 scripts/run_all_checks.py --mode full --format json --summary-only
```

## 15. Acceptance Criteria

设计实施完成必须同时满足：

1. 只有 wizard 是公共任务入口，但 loop、Ultra、workflow modifier 仍可发现和显式调用。
2. 所有 executable wizard routes 都有 deterministic `workflow_control_decision`。
3. control-only route 不初始化 foundation、不生成完整 route packet/contract。
4. complex/loop/resume route 仍保留完整 workflow、evidence 和 Verification 能力。
5. `<IMPLEMENTATION_ROOT>/test` 永远是固定治理根和默认测试根。
6. 只有 confirmed framework-native locations 可以与 `test/**` 一样满足测试共变更候选条件。
7. Loop canonical 和兼容调用都归一化为 bounded workflow loop。
8. Ultra 每次都明确显示 target 8；有效并发低于 8 时一定有 Downshift Record。
9. Ultra 不因低于 8 自动阻断任务，也不伪造 work units/agent evidence。
10. 完成声明仍由 Verification Gate 决定。
11. worker 不 commit、不 push，force push 保持禁止。
12. 所有相关 schema、selftests、capability、registry 和文档一致。

## 16. 风险与回滚

### 主要风险

- `public_entry` 语义迁移可能影响现有 trigger eval 和安装发现。
- workflow admission 与完整 runtime 拆分可能出现部分 route 漏控制。
- test adapter 放宽若缺少 confirmed 状态，会把任意测试路径误计为有效。
- `agent_floor` 弃用可能破坏消费旧字段的 UI 或 selftest。
- loop CLI 转调 workflow 时可能改变 artifact path 和状态枚举。

### 回滚原则

- 每个 slice 单独版本、单独验证、单独回滚。
- 新 schema 字段先 additive，再迁移消费者，最后弃用旧字段。
- 旧调用语法至少保留一个完整发布周期；本设计建议 loop/Ultra modifier长期保留。
- test manifest 缺新字段时回退到当前严格规则。
- workflow admission 失败时阻断执行，不静默绕过。
- Ultra 新 planner 回滚时仍保留 target 8 的用户可见表达。

### 16.1 Consumer 迁移顺序

每个 schema 变更统一采用：

1. schema/validator 先接受新字段；
2. producer 双写旧字段和新字段；
3. consumer 优先读新字段、缺失时回退旧字段；
4. selftest/registry/UI 全部完成迁移；
5. 切换默认行为；
6. 至少经过一个完整发布周期后，才允许移除旧字段写入。

### 16.2 每 Slice 可执行回滚

| Slice | 回滚触发 | 回滚动作 | 兼容窗口 | 回滚验证 |
| --- | --- | --- | --- | --- |
| 1 元数据 | schema/registry/安装发现失败 | 回退 capability producer；validator 继续兼容新字段但不要求；恢复旧 direct activation 读取 | 至少 1 release 双读双写 | schema、capability、trigger、registry tests |
| 2 Workflow Admission | executable route 漏 control 或 control-only 误写 artifact | 关闭 admission-v2 默认开关，恢复现有 managed-auto route；保留 decision 日志供诊断 | 新旧 route decision 双读 1 release | route matrix + artifact absence tests |
| 3 Ultra Planner | effective/refill/evidence 计算回归 | 恢复旧 planner 计算；producer 继续输出 declared target 8 与旧 `agent_floor` | `agent_floor` 双写 1 release | ultra/profile/refill/cleanup tests |
| 4 Test Adapter | confirmed location 误放行或旧 manifest 失败 | 禁用 native-location acceptance，旧 manifest 和新 manifest 都退回严格 `test/**` | manifest schema 双读不少于 1 release | case matrix、strict/path/junction tests |
| 5 Loop Adapter | 状态、路径或幂等映射漂移 | compatibility CLI 切回旧实现；保留 canonical artifact，不删除已有 state | 旧 CLI 与 adapter 并存 1 release | loop CLI、state、idempotency、resume tests |
| 6 文档瘦身 | routing/触发说明失配 | 恢复上一版活动文档；不回滚已验证 deterministic 行为 | 不适用 | docs/routing/trigger consistency |

回滚必须以整个 consumer 集合为边界：metadata、planner/adapter、UI/registry 和 selftest 成套回退，不能只回滚单个文档或单个字段。

## 17. 预期变更边界

后续 implementation plan 可以触及：

- 8 个目标 skill 的 `SKILL.md`、capability、VERSION 和必要 references。
- `schemas/wuyong-skill-capability.schema.json`、`docs/skill-capability-metadata.md` 及 capability validator/sync/build/selftests。
- wizard routing/delegation/habit deterministic scripts。
- workflow bridge/orchestrator/compiler 的 admission 接口。
- optimize-test checker、manifest schema、case matrix。
- loop facade adapter、trigger eval 和 selftests。
- generated capability registry（只能通过生成脚本更新）。
- README、WUYONG_SKILL_CLUSTER、routing/coverage 和 release notes。

默认不触及：

- 旧 Supervisor/browser/tmux 控制面恢复。
- 用户 Codex 配置。
- 外部第三方 skills。
- commit/push/PR。
- 与这 8 项设计无关的业务工程源码。

## 18. 下一阶段 Gate

本 spec 经用户书面复核后，下一步只能进入 `superpowers:writing-plans`，生成逐 slice implementation plan。计划批准前不修改 skill 行为；源码修改、commit 和 push 分别遵守现有授权边界。
