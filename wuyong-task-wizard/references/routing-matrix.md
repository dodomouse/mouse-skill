# Routing Matrix

## Public Entry And Modifier Normalization

public menu removed；`public_menu_count: 0`。公开入口只有 `$wuyong-task-wizard <task>`；public modifier surface 为 workflow-runtime、habit-ultra、loop-task。路由记录 `selected_route_source`，菜单状态为 `not_applicable_menu_removed`。

下表是内部 route slice template，不是用户菜单。

| route | 默认执行 | slice | 方法 | 持久化 |
| --- | --- | --- | --- | --- |
| `healthcheck` | Direct Execution | `healthcheck-slice` | native Codex verification | 否 |
| `bugfix` | Direct Execution | `bugfix-slice` | native Codex diagnose/fix/verify | 否 |
| `code-analysis` | Direct Execution | `readonly-analysis-slice` | native Codex analysis | 否 |
| `small-task` | Direct Execution | `vertical-slice` | native Codex plan/implement/verify | 否 |
| `large-playdown` | Managed Workflow | `playdown-plan-slice` | native planner/playdown/verify | 是 |
| `takeover` | 按状态决定 | `takeover-readonly-slice` | native Codex + task context | 已有状态时 |
| `writing.factual` | Direct Execution | `factual-writing-slice` | `writer-system` / Factual Writing Engine | 否 |

`code-analysis` 的前端控件、接口数据流与业务语义子型可 lazy-load `wuyong-frontend-business-map`；“分析前端代码”仍是 Direct Execution 的只读分析，不自动启用 workflow 或外部 provider。

历史 factual writer 名称只作为 legacy alias 迁移输入；它不是 discoverable skill，解析时不得加载为 skill，而是归一化到 `writer-system` / Factual Writing Engine。

## Direct Execution

Instruction Analysis → 调查 → 修改 → 验证 → 输出。普通 route 的 `required_route_skills` 不含 `superpowers` 或 `wuyong-workflow-runtime`；不创建 task number、runtime artifact 或 final output copy。

## Managed Workflow

只有显式 workflow/loop modifier、多阶段长任务、持久化恢复、bounded recovery 或多个需协调的独立 work units 才进入 Workflow Admission / Control。状态仍兼容 `control-only | contract-required | full-runtime | blocked`，但 Direct Execution 不必调用 admission。`control-only` 为旧/显式兼容判断，必须 `no-runtime-artifact`。

## Provider Selection

| 输入 | selection | adapter | unavailable |
| --- | --- | --- | --- |
| 普通 bugfix/feature/review/verification | `native-primary` | 不加载 | `not-required` |
| “使用 Superpowers”或具体 `superpowers:*` | `external-selected` | lazy-load | native fallback |
| 显式 provider 不可用 | `external-unavailable-native-fallback` | 审计后退出 | 继续 native |
| “必须使用，否则停止”且不可用 | `blocked-by-risk-policy` | 审计后退出 | block |

磁盘存在或已安装不能自动选择 provider。Verification Gate 始终是 completion authority。

## Authorization

- 工程写入动词授权当前仓库内普通修改与测试，不需要额外确认。
- 只读分析直接允许。
- 仓库外、生产、凭据、系统配置、不可逆迁移、付费服务为 `needs_user_decision|block`。
- 用户明确 commit/push 时不重复确认；force push 禁止。

## Large Playdown Route

多阶段长任务进入 Managed Workflow，可在 current active slice 内并发无冲突 work units；跨 slice 保持依赖顺序。默认连续推进，不要求 “formal execution before approval”；风险边界仍可暂停。

## Delegation

canonical `wuyong-habit` 是 profile authority。Ultra declared target 为 8，effective target is 0..8。只有 materialized ready work units 和包含 `runtime_agent_id|spawn_call_id` 的真实 spawn evidence 才能声称 delegation；无法补位时记录 Downshift Record 和 `continuous_refill` 状态。

## Explicit Optional Gate

scaffold 和 publish 是 explicit optional gate。用户原始指令明确相应动作即构成授权范围；发布仍需 Verification、Change Impact、Human Ownership 和 no-force-push 检查。
