# wuyong-task-wizard

## 定位

`wuyong-task-wizard` 是 Wuyong Skill Cluster 的唯一公开任务入口。用户直接描述任务；wizard 先做 Instruction Analysis，再选择内部 route。它不显示固定菜单，也不要求用户记住内部 module。

```text
$wuyong-task-wizard <task>
$wuyong-task-wizard $wuyong-workflow-runtime <task>
$wuyong-task-wizard $wuyong-habit-ultra <task>
$wuyong-task-wizard $wuyong-loop-task <task>
```

已有六位任务编号时，`$wuyong-task-wizard 123456` 进入 resume/preflight。`-s|--supervisor` 仅保留解析兼容，返回 `blocked-control-plane-removed`，不会恢复旧 Supervisor 控制面。

## 默认架构

```yaml
default_method_provider: native-codex
external_method_provider_policy: explicit-or-opt-in
superpowers_default_enabled: false
superpowers_required: false
```

- 调试、计划、实现、测试设计、review 和 verification 默认由 Codex 原生能力与 Wuyong 原生 gate 完成。
- 普通 route 不加载 external adapter，不生成 Superpowers `MethodInvocation`，不检查 provider catalog/trust，也不把 `superpowers` 放入 `required_route_skills`。
- provider 在磁盘存在或已安装都不会自动启用。
- 只有用户明确写“使用 Superpowers”、调用具体 `superpowers:*`、设置 `superpowers_enabled=true` 或使用旧的明确 modifier 时，才 lazy-load adapter 并做 trust verification。
- 显式 provider 不可用时默认回退 native Codex；只有“必须使用，否则不要继续”才阻断。
- provider output 只是 evidence input；Verification Gate 始终拥有完成权限。

## 原始工程请求的授权

用户使用“修改、修复、实现、开发、重构、优化、更新、删除冗余代码、补充测试、改造”等工程动词时，原始请求已经授权当前目标仓库内的相关读取、普通写入、必要代码/测试创建和本地验证。wizard 不再逐项询问是否分析、修改文件、增加测试、运行测试或进入下一阶段。

以下边界仍需 `needs_user_decision|block`：

- 用户未授权的 commit、push、PR 或 publish；force push 永久禁止；
- 仓库外写入、系统级配置、credential/secret；
- 生产环境、不可逆迁移、大规模用户数据删除；
- 付费或明显产生成本的外部服务；
- 无法确认目标仓库/分支，或无法通过技术判断消解的业务冲突；
- 明显超出原任务范围的破坏性修改。

用户原始请求已明确 commit 和/或 push 时，不再重复确认同一意图；发布前仍运行 Verification、Change Impact、Human Ownership 和 allowed-path package review。force push 不因任何普通授权放行。

## Direct Execution：默认路径

只读分析、healthcheck、单 bug、小功能、单模块/文档修改、普通测试补充和依赖清楚的中等任务默认直接执行：

```text
Instruction Analysis → 调查 → 修改 → 验证 → 输出
```

Direct Execution 只在内存中维护轻量 slice：

```yaml
goal:
scope:
allowed_root:
done_when:
verification:
high_risk_actions:
```

它不要求 Workflow Admission，不创建 workflow runtime artifact，不分配六位任务编号，不创建 `codex_context` / `codex_artifact`，不写 Closeout Sync Report 或 final output artifact copy，也不因这些文件不存在而阻断最终回复。

## Managed Workflow：按需路径

只有以下情况进入 Managed Workflow：

- 显式 `$wuyong-workflow-runtime` 或 `$wuyong-loop-task`；
- 多阶段长任务或多个确需协调的独立 work units；
- 跨会话持久化、已有 workflow resume/takeover；
- bounded recovery、lease、queue 或完整 evidence ledger。

Managed Workflow 才运行 `Workflow Admission / Control`，并按需创建 project-local runtime roots：

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

`wuyong-workflow-runtime` 只控制当前 active slice，`wuyong-task-playdown` 只组织依赖与 waves。原始工程请求已授权的 repo-scoped write slice 默认 `auto-within-contract` 连续推进，不需要逐 slice 再确认。完整 allowed-files、change budget、runtime observation、lease、queue、artifact manifest 和 recovery state 仅由复杂 workflow 使用。

## 原生工程纪律

Bugfix 默认遵循：稳定复现 → 收集证据 → 根因定位 → 最小安全修复 → 回归测试 → 相关验证 → 影响检查。不得把“完整 TDD 仪式”机械套到所有 bug。

协议解析、算法、数据转换、状态机、版本兼容、稳定缺陷和复杂边界优先 TDD；UI 视觉、探索原型、构建配置、文档、临时诊断、难隔离硬件和无可行单测入口的改动不强制 RED/GREEN/REFACTOR，但仍需有效验证。

简单行为修改只需轻量 acceptance/regression/verification command；复杂协议、迁移、安全和状态机使用完整 Test Oracle Contract。

仅跨模块重构、公共接口、协议/持久化格式、并发/资源生命周期/安全、大范围 diff、发布/合并准备或用户明确要求时强制独立 review。普通小修改执行 scoped impact review 即可。

## Habit 与真实 delegation

canonical `wuyong-habit` 是 profile authority。lite/full/ultra 的 baseline preference 为 2/4/8，实际 effective count 受 ready work units、host capacity、冲突、风险和验证能力限制。显式 Ultra 的 declared target 为 8、effective 为 0..8；真实 delegation evidence 必须含 `runtime_agent_id|spawn_call_id`。无法真实 spawn 时记录 Downshift Record 和 `host_capability_required`，不得用角色扮演补证据。

## 持久化与恢复

只有用户明确要求保存上下文、Managed Workflow、bounded loop、takeover/resume，或长时间多阶段任务才加载 `wuyong-task-context` 并持久化。六位任务号继续兼容 resume/preflight；普通新 Direct Execution 不分配任务号，也不输出 task-context footer。

raw log、trace、截图、视频、JSON dump 和二进制只写 `ARTIFACT_ROOT`；`CONTEXT_ROOT` 只写摘要、manifest、handoff 与 links。`KNOWLEDGE_ROOT` 继续 proposal-first，verified promotion 需要治理和用户确认。

## Verification 与输出

Verification Gate 是 completion authority：

- 未实际运行验证命令，不得声称通过；
- 未检查输出与 exit code，不得声称完成；
- 无法验证时明确标记 `unverified|partial|blocked`；
- 有 diff 时执行与风险相称的 Change Impact Review；安全敏感 diff 触发 Security Review。

普通任务默认输出：

```text
结果
主要修改
验证结果
剩余风险（仅存在时）
```

机器状态只在 Managed Workflow JSON/artifact 中保存。长任务约每 30 秒输出简短进度，不向用户倾倒控制面 YAML。

## 安装与验证

根安装器默认安装 repo-managed `wuyong-*` skills；Superpowers 默认不安装、不注册、不检查。需要显式处理时使用：

```text
--with-superpowers
--check-superpowers
--plan-superpowers-install
```

旧 `--skip-external-dependencies` 继续兼容；CLI-Anything 和 Ralph Loop 的默认用途不变。

```bash
python3 scripts/run_route_engine_selftest.py
python3 test/test_external_method_adapter.py
python3 test/test_external_dependency_bootstrap.py
python3 scripts/run_forced_workflow_semantics_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/validate_skills.py
```
