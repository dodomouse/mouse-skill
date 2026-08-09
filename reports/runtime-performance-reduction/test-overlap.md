# Runtime Test Overlap

## Baseline overlap

| check | covers | duplicate | baseline duration | decision |
| --- | --- | --- | ---: | --- |
| `run_wizard_scope_lock_selftest` | Scope create/audit/no_touch/lease/legacy | embedded internal selftest 与 root unittest 重放同义 fixture | 本轮 authoritative 794.799s；用户历史约 599s | wrapper 只运行 root authoritative unittest 的两个独立 temp-repo shard与 mirror parity |
| Scope internal selftest | 安装包内 Scope 行为 | repository wrapper 曾再次调用 | included above | 安装包保留；repository wrapper 不再重放 |
| `sync_scope_guard_runtime` | `.source` → deployed/mirror parity | deployed copy check | small | 只做 materialization/hash parity，不跑业务 fixture |
| `run_verification_gate_selftest` | Gate/runtime/runner/generated diff | Full 曾另跑同一 23-case module selftest | 272.898s | canonical 23-case leaf 一次 + thin-loader check |
| `task-context-selftest` | 77 个 Task Context 测试 | `task-context-platform-snapshot-selftest` 完全包含其中 | 78.333s | Full DAG 只保留一次 |
| `workflow-runtime-selftest` | admission/state/recovery/reconcile | all-skill selftest 再调用公开 Skill | 26.725s | leaf identity 去重 |
| `task-resume-selftest` | candidate/rank/drift | all-skill selftest 再调用公开 Skill | 30.626s | leaf identity 去重 |
| `audit-with-all-selftests` | Wizard/Context/trigger/routing/consolidation | 顶层 leaf 已覆盖 | large | 从默认 Full DAG 移除嵌套 composite；显式模式仍可运行 |
| all-skill-selftests | 公开 Skill selftests | Workflow/Resume/Wizard direct leaves | cumulative | 已有 direct leaf 不在聚合器内重跑 |

明确消除 10 次重复 leaf script invocation；其中 Verification 重复 23-case 约节省 240 秒。Quick 顶层 check 从 72 降到 28（-44，-61.1%）；静态 Full base DAG 从 106 到 105，Windows protected Full 另有 1 个动态 all-skill aggregate，最终汇总 106 checks。净数量变化小，因为同时新增 perf/complexity 两项，性能收益来自删除嵌套内容而非删除覆盖。

## Tiering

### Tier 1 — Smoke

28 个 leaf，覆盖 schema/registry、critical Scope happy path、Policy true boundary、Verification exit-code oracle、runtime perf/complexity guard。完整 Runtime selftests 保留在 Full。

### Tier 2 — Targeted

按 changed component 运行完整 Scope、Verification、Workflow、Task Context/Resume selftest；同一 fixture 在一次 invocation 中只出现一次。

### Tier 3 — Full

release 与核心 Runtime 大改运行 105 个 check 的完整 DAG；不允许默认 composite 调 wrapper 再隐式重放 leaf。

## Resource classes

| resource class | examples | scheduling |
| --- | --- | --- |
| `cpu` | pure schema/static tests | 可并行 |
| `git_repo` | 共享 Git fixture 状态 | 同 class 全局串行 |
| `scope_repository_index` | active-write/session index | 同 class 全局串行 |
| `process_registry` | task-owned process lifecycle | 同 class 全局串行 |
| `browser` | desktop/browser adapters | 同 class 全局串行 |
| `filesystem_global` | install/current home/global temp | 同 class 全局串行 |

多资源锁按 class 名排序获取并在 `finally` 中释放。`parallel_safe=False` 的 barrier 语义保留；跨 suite 进程的资源冲突不由本进程锁协调。
