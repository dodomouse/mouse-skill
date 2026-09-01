# Deterministic Runtime Hot Path

本文只描述当前执行热路径及其事实所有者。新增 Runtime 层必须证明其职责不能并入以下现有层；
投影、envelope、receipt 或兼容字段本身不构成新增层的理由。

## Direct write task

```text
Scope create-session
  -> one mode-bound workspace observation
  -> optional bounded read-only Agent Map Context
  -> native work
  -> one final workspace observation
  -> FinalScopeAudit
  -> risk-related verification
  -> final report
```

`WorkspaceObservation` 是一个一致性时间点、与 Scope Session 模式绑定的 Git/filesystem 事实；
分类、映射和诊断是消费该对象的纯
计算。当前路径恰好在 create 和 final 各采集一次；reclassification 复用 final observation，不在
中间 helper 重采样。Git 模式中 clean tracked file 的 baseline 是 Git HEAD，不在任务开始时全量
内容 hash。`no_touch`、workspace escape、readonly/freeze 和 unrelated change 仍 fail closed。

Agent Map Context 不是持久化热路径层。Wizard 只在任务确需实现、业务或外部知识事实时查询既有
Code Map、Business Map `CONTEXT.md` 或 Business Knowledge Review Pack，按 task/assignment 与 token
budget 返回稳定切片。它不 BUILD/refresh Map、不联网、不创建 task/codex_context/artifact；source
缺失、陈旧、部分覆盖、盲区或截断时只返回 gap，由 Agent 用当前源码或更窄查询补证据。

## Verification

```text
Runner -> CommandEvidence
Scope  -> FinalScopeAudit
CommandEvidence + FinalScopeAudit -> Verification Gate
```

Runner 在一次流式捕获中产生 return code、timeout/truncation、bounded output 和 digest，不再自行
落盘后重读；Gate 保留一次 authoritative evidence read-back。Verification trusted hot path 直接消费
canonical `FinalScopeAudit`，不重新计算或重新解释 Session 绑定模式的 workspace diff；
standalone/untrusted payload 仍走一次
fail-closed pure evaluator。
验证生成合法 snapshot/codegen/lock/formatter/golden 变化时，运行有界 reconciliation：更新 Scope，
只重跑受影响验证；稳定重复变化收敛，持续非收敛变化报告 `unverified`，不向用户索取普通本地
确认。

## Managed Workflow

```text
admission
  -> secure state load/CAS save
  -> work-unit scheduling
  -> recovery signals
  -> result reconciliation
  -> final Scope + Verification Gate
```

这些是职责而不是新增 manager/class。`10/3/2` 的阈值决策集中解释为
replan/change-hypothesis/gather-evidence 信号；bridge/loop 仍保留必要 compatibility normalization。
安全控制文件
读取、CAS、atomic replace、lease、symlink/reparse defense 和 unknown external outcome
reconciliation 保持 fail closed。orchestrator 的同一只读操作链复用安全 load，mutation 的锁内
authoritative integrity validation 只执行一次；bridge/loop 仍保留旧 schema 所需的少量 normalization，
但不拥有第二套 save/reconcile 真相。

## Resume

```text
secure lightweight snapshot metadata inventory
  -> evidence-ranked shortlist
  -> secure canonical snapshot/state validation
  -> bounded workspace drift reconciliation
  -> continue through Wizard lifecycle
```

inventory 仍通过 anchored/verified-parent secure read 校验每个 snapshot envelope，不是独立持久化
索引。存在 unfinished candidates 时，completed history 不完整加载 workflow state；shortlist 和
最终选中项仍做 canonical validation。候选 dominance 依次使用 explicit task id、active valid lease、workflow/run
identity、branch/worktree 和其他确定性证据。Recency 只在已有明确 workspace/workflow/task 匹配时
打破同语义候选的平局；同仓同 branch 但业务目标不同且无 dominance 时返回 ambiguity。

## 性能与回归证据

- `scripts/runtime_perf_selftest.py` 使用固定 synthetic repository，主要断言 Git subprocess、文件
  扫描和 SHA 次数；wall clock 只作诊断。
- `scripts/runtime_complexity_guard.py` 阻止退役授权架构和重复 Scope truth 层重新出现，并输出当前
  静态复杂度指标。
- `scripts/run_all_checks.py.source` 的 leaf check 只在 DAG 中出现一次；suite/group 不应嵌套重跑相同
  fixture。同一 suite invocation 内，相同非 CPU resource class 以进程全局锁串行，CPU 可共享；
  不同外部 suite invocation 不由该锁协调。
