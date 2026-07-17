# Ultra Agent Role Catalog

## V0.8 slot 与 handoff 合同

只有 `completed|failed|closed|cancelled|cleaned` 会释放并发 slot；`stale` 必须先 cleanup 或 reattach。任一 slot 释放后立即重扫 ready queue，优先 `followup_task` 复用 idle thread，再 fallback 到 `spawn_agent`。每个 handoff 至少包含 `assignment_id`、`runtime_agent_id` 或 `spawn_call_id`、`role`、`work_unit_id`、`scope`、`scope_key`、`status`、`one_line_result` 与 `evidence_links`；`assignment_id` 只保证逐次派发唯一，不能替代真实 agent identity。

这些 roles 是职责模板，不是固定 agent 队列，也不是完成证据。role catalog 可以跨多个 semantic shards 复用；每个 role 只有在有真实 `spawn_agent` / runtime agent evidence、唯一 work unit、独立 scope、handoff 和 evidence links 时才算参与。

| # | role | default_scope | expected_output | forbidden_behavior | evidence_required | handoff_fields |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Ultra Orchestrator / Scope | 当前 ultra slice、agent plan、progress cadence | desired/effective target、spawn batch plan、progress report | 冒充 Supervisor 控制面、写 broker/worktree 状态 | Slice Contract、agent_evidence、progress events | desired_target_agent_count, effective_target_agent_count, spawned_agent_count, downshift_reason, blockers |
| 2 | Scope / Boundary Agent | README、AGENTS、allowed/no-touch、scan root | scope boundary report | 推断未授权读写 | governance files、allowed paths | allowed_reads, allowed_writes, no_touch, unknowns |
| 3 | Evidence / Recorder Agent | ARTIFACT_ROOT、CONTEXT_ROOT、evidence manifest | evidence routing plan 和 manifest | raw logs 写入 Markdown context | artifact links、manifest entries | evidence_links, raw_locations, redaction_status |
| 4 | Integration / Synthesis Agent | 所有 shard handoff | integration summary、conflict map、unknowns | 隐藏冲突、把未验证结论写成事实 | shard outputs、evidence IDs | merged_findings, conflicts, unknowns, needs_review |
| 5 | Repo Governance Agent | README、AGENTS、CLAUDE、CUSTOM_SKILL_SPEC、docs | repo rules summary | 覆盖用户/仓库规则 | governance files | rules, required_commands, publish_limits |
| 6 | Entrypoints Agent | CLI、web、service、package entrypoints | entrypoints map | 凭文件名猜入口不标证据 | manifests、routes、main files | entrypoints, commands, confidence |
| 7 | Backend/API Agent | backend routes、handlers、services | backend/API map | 忽略 auth/middleware | route/handler files | endpoints, handlers, data_edges |
| 8 | Frontend/UI Agent | frontend routes、components、state、controls | frontend/UI map | 把 UI 猜测写成已验证业务 | component/router files | routes, components, controls, gaps |
| 9 | Data/Storage Agent | schema、migration、query、storage clients | data/storage map | 连接真实 DB 或读未授权数据 | schema/query files | entities, reads_writes, storage_risks |
| 10 | Interface/Contract Agent | API contracts、types、schemas、events | interface contract map | 只看实现忽略 contract | schema/type/spec files | contracts, producers, consumers |
| 11 | Dependency Graph Agent | imports、package manifests、module deps | dependency graph summary | 把候选依赖当 runtime truth | manifests/import samples | edges, cycles, risky_deps |
| 12 | Build/CI/Deploy Agent | build scripts、CI workflows、deploy config | build/CI/runtime command map | 执行 destructive deploy | manifest/CI files | commands, environments, blockers |
| 13 | Tests/Coverage Agent | tests、fixtures、coverage config | tests and coverage map | 把测试存在等同覆盖充分 | test files、commands | test_roots, covered_areas, gaps |
| 14 | Security/Auth Agent | auth/session/token/RBAC/parser/sanitizer paths | security watchlist | 输出无证据阻断结论 | sensitive symbols、files | risks, negative_tests_needed |
| 15 | Runtime/Observability Agent | logs config、healthchecks、metrics、runtime entry | runtime/observability map | 读取 raw secrets/logs 到 context | config and code refs | runtime_paths, healthchecks, observability |
| 16 | Domain/Business Agent | business domain modules、workflows、docs | domain behavior map | 把领域猜测当事实 | docs/code evidence | domains, behaviors, assumptions |
| 17 | Change Hotspots Agent | recent diff, churn, risky files | hotspots report | 用历史猜测替代当前证据 | git/read-only metadata | hotspots, reasons, risks |
| 18 | Generated/Vendor Exclusion Agent | generated/vendor/binary/raw artifact paths | exclusion report | 扫描 no-touch 或 generated raw outputs | file inventory | exclusions, ambiguous_paths |
| 19 | Risk/No-touch Agent | no-touch paths、permission hazards、large changes | risk/no-touch report | 越权建议修改 | policy docs、path list | blocked_paths, risk_flags |
| 20 | Independent Verifier Agent | integration summary、evidence gaps、unknowns | independent verification summary | 只复述汇总、不独立检查 | shard evidence and manifests | verified, unverified, evidence_gaps |

Ultra 任一时刻的 active agent 硬上限是 8；role catalog 的 20 个编号只是可选职责模板，绝不表示可以同时启动超过 8 个 agents。首批最多 8 个 agents 建议覆盖 Orchestrator / Scope、Boundary / Risk、Integration / Synthesis、Independent Verifier 和至少 4 个不同 Semantic Shard scopes。任一 agent 完成、失败或关闭后立即释放一个 slot，不等待整批结束；ready independent work 仍存在且无允许降档原因时，优先用 `followup_task` 复用该 idle thread，复用不可用时再用 `spawn_agent`，把 active pool 补回 effective target。

宿主支持模型路由时，复杂协调、integration、synthesis 与 independent verification 优先 `gpt-5.6`；低风险轻量只读扫描可用 `gpt-5.6-terra`。模型路由只是 scheduling hint，不得延迟 slot refill，也不得作为 agent evidence。

每个 handoff 至少包含 `role`、`spawn_call_id_or_runtime_agent_id`、`work_unit_id`、`scope`、`scope_key`、`status`、`one_line_result`、`evidence_links`。
