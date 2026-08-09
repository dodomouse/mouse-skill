# Runtime Performance Reduction Findings

起点为 `main@981f76f8d88f617b98227216168f738a3ae9d7c5`。结论来自起点代码的真实临时仓 profile、静态调用审计和本轮定向自测；优化后补测只用于说明当前阶段成本，不冒充 baseline。

## Critical

| 发现 | 起点证据 | 决策 |
| --- | --- | --- |
| Scope 重复采集 Git 事实 | 同一 synthetic fixture：完整 create 12 个 Git subprocess，完整 final audit 13 个；真实工作树单次 Git 进程约 0.65–0.85 秒 | 每个 audit phase 只构建一次 observation，后续分类为纯计算；current v5 Session load 不再调用 Git |
| ignored 集合枚举后逐文件 hash | 起点 synthetic fixture：create 621 次、final 622 次 SHA；其中 550 个 volatile ignored 文件进入热路径 | Git pathspec 在枚举前剪除已知 volatile roots；`no_touch` 使用定向 ignored 查询；clean tracked 以 HEAD 为 baseline。未知 nonvolatile ignored 仍保留一次 repo-level enumeration/hash 作为残余安全成本 |
| Scope wrapper 重放等价 fixture | internal selftest 与 root unittest 重复 create/audit/lease/legacy 场景；本轮起点实测 794.799 秒 | repository wrapper 只运行 authoritative root unittest shards 与 mirror parity，不再重放 embedded internal selftest |

## High

| 发现 | 起点证据 | 决策 |
| --- | --- | --- |
| Verification 反复 Scope audit/reinterpretation | 普通路径 2 次真实 audit；generated 路径 4 次真实 audit，分别占总耗时 64.6%/71.4% | 保留命令前后不同一致性时点的 observation；generated 稳定路径降为 3 次，reclassification 复用同一 FinalScopeAudit，Gate trusted hot path 不再二次解释 Scope |
| Verification 输出重复读取 hash | runner 落盘后再读 evidence file；Gate 又做 authoritative read-back | runner 复用捕获时 digest；Gate 保留唯一安全 read-back |
| Gate deployed runtime 是大型逐字镜像 | core/source/runtime 三份各约 661 LOC | canonical core + path-anchored thin loader；只验证 parity/loader contract |
| Resume 对历史候选重复加载 workflow state | 起点典型 100 completed + 1 unfinished 约 204 次 workflow state validation | 安全读取轻量 snapshot metadata inventory 后 shortlist；只对 shortlist 完整验证 state，最终选中项仍 canonical secure revalidation |
| Resume 把 recency 混入 dominance | `saved_at` 令 latest 几乎总是唯一 winner | evidence rank 与 recency 分离；同仓同分支但不同业务目标、无明确 dominance 时返回 ambiguity |
| Resume workspace 重复采样 | auto-resume 选择前与 reconciliation 各采样一次，共 8 个 Git subprocess | 同一安全操作链复用已采样 workspace observation，降至 4 个 Git subprocess；explicit task id 仍自行采样 |
| Workflow 重复 load/hash/save | `export_resume_packet` load 后 `next_action(state_path)` 再 load；事务内 artifact integrity 重复 2–3 轮 | pure next-action 消费已验证 state；锁内保留唯一 authoritative integrity validation |
| active-write lease 扫描所有历史 Session | stale other-repository legacy Session 可拖入迁移或使注册失败 | repository active index 只 shortlist 同仓 live peer，并安全复验 canonical Session；index 损坏可重建，index/Session 两写崩溃证据保守保留至 expiry |

## Medium

- `.source` 是 Windows SafeNet canonical owner，`.py` 是生成的 deployed copy。它增加能力哈希、安装与维护成本，但普通 Runtime 不会双 import；现阶段保留并只做生成/parity。
- Workflow `10/3/2` 兼容字段仍在 admission/schema/status 投影中；真正阈值解释只在恢复决策处产生 advisory signal。跨层少量 normalization 为旧持久化数据兼容而保留。
- suite 的 resource class 锁只在单个 suite 进程内有效，且同一 class 全局串行，并非按 repository key 细分。
- explicit independent review 的 `review_bundle.py` 仍对每个 changed file 执行 `git show`，显式大 diff 时是 O(N) Git subprocess；不在普通热路径。
- Resume 尚无持久化 candidate index；每个 snapshot envelope 仍需 secure metadata read。所有历史任务均 unfinished 时，为保持 active lease 优先级仍需 `N+1` 次完整 state validation。

## Keep

以下能力即使有 I/O 成本也不得削弱：

- `no_touch`、repository escape、unrelated change；
- POSIX `O_NOFOLLOW`/anchored descriptor、Windows verified-parent handle/reparse rejection；
- CAS、atomic replace、lease、identity revalidation；
- force push、PR、raw secret、production/payment/irreversible external boundaries；
- unknown non-idempotent external outcome reconciliation；
- 真实命令、exit code/oracle、最终 actual Git diff 与风险 mapping。

## Schema/field consumer audit

| field family | current writer/readers | runtime effect | decision |
| --- | --- | --- | --- |
| retired Scope authorization/decision fields | 无 current writer；negative regression tests only | none | 保持删除，并由 complexity guard 禁止重引入 |
| caller changed-files claim | optional caller / Scope diagnostics | diagnostic only | 保留诊断，不得恢复 equality gate |
| old opaque Host capability/provenance | legacy compatibility readers/tests | ordinary PASS 无作用 | 只保留兼容 reader，不恢复 completion authority |
| `max_iterations/same_failure_limit/no_progress_limit` | Workflow admission/schema/status | advisory recovery signals | schema 兼容保留，阈值决策单点化 |
| snapshot/workflow/CAS digests | Task Context/Workflow/Resume | safety critical | 保留，减少同一安全读取链内重复验证 |
| reviewer identity/fixed diff/findings | optional independent review | 显式 reviewer 验证 | 保留 reviewer != implementer 与 fixed diff 绑定 |

逐字段、逐 reader 的全仓 schema consumer inventory 本轮未完全建立；这是残余复杂性，不能据此宣称所有兼容字段均已清除。
