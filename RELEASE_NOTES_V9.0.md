# Release Notes V9.0

发布日期：2026-07-25

V9.0 将 Wuyong Skill Cluster 收口为面向强 Agent 编码模型的精简任务入口。Wizard 只负责理解、风险授权、可选运行时准入、验收和报告；技术分析、实现、调试、测试与普通自审由原生模型直接完成。

## 强模型基线

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
weak_model_compatibility: best-effort
```

弱模型仍可 best-effort 使用合同，但不因此恢复固定菜单、阶段审批、认知型 helper 或无证据完成声明。

## Wizard 六项职责

1. Instruction Analysis
2. Risk Classification
3. Authorization Boundary
4. Optional Runtime Admission
5. Verification Gate
6. Final Reporting

技术执行不是 Wizard 的第七项职责。work-unit 拆分、委派、冲突检查和结果摄取只在 Optional Runtime Admission 后由 runtime tools 承担。

## Direct Execution 零开销默认

普通分析、healthcheck、单 bug、小功能、单模块、文档、测试和依赖清楚的中等任务默认：

```yaml
visible_or_persisted_plan: none
routine_user_confirmations: 0
runtime_artifacts: none
task_number: none
delegation: single-agent
```

工程动词已经授权当前仓库内的相关读取、修改、必要测试和本地验证。只有业务结果不明确、目标范围无法确定、仓库外写入、系统配置或凭据、生产、不可逆变化、大规模数据删除、付费服务、未授权发布或明显超范围破坏性操作才询问或阻断。

## 原生 Test Evidence

`wuyong-optimize-test` 不再作为 discoverable skill。Test Evidence 迁入 `wuyong-task-wizard/internal-runtime/test-evidence/`，只负责：

- 发现项目原生测试结构、runner 和配置；
- 建立 Source/Test Mapping；
- 记录命令、完整退出码、Evidence 和 waiver；
- 阻止“测试存在但未运行”被写成通过。

它不规定固定测试目录，也不承载 TDD、bugfix 或测试设计方法论。`tests/`、`test/`、JVM source sets、JavaScript/TypeScript spec、Go test、Rust inline test、CMake target 和 .NET test project 都可按项目事实复用。

## 风险驱动 Review

普通小改动由实施者检查 diff、相关测试和明显影响。独立 Review 只在公共接口/协议/持久化、安全/权限、并发/资源生命周期、数据迁移、大范围跨模块重构、发布/合并准备或用户明确要求时强制。

`wuyong-codereview` 保留为按需 Reviewer 工具；它不拥有完成权限。

## Runtime Foundation 与真实并发

只有依赖满足、无共享写状态且 Owned Paths 不冲突的独立 work unit 才允许并发。每次真实委派绑定唯一 `assignment_id` 与宿主可核验的 runtime identity；Worker result 只是 Verification 的 Evidence input。

宿主没有真实 subagent 能力时，默认回退单 Agent 连续执行。只有用户明确把真实并行设为硬前提时才阻断。不得为凑 Agent 数拆任务，也不得把角色扮演、计划或 Worker 自报当作真实委派。

## 删除重复认知层

以下内部 module 从 registry 删除，其方法由强模型原生工程能力与精简 gate 覆盖：

- `wuyong-bugfix-discipline`
- `wuyong-change-impact-reviewer`
- `wuyong-diagnose-loop`
- `wuyong-external-capability-adapter`
- `wuyong-tdd-slice`
- `wuyong-verification-orchestrator`

discoverable skill 数量从 8 收口到 7；内部 module 数量从 35 收口到 29。旧第三方方法执行链不再属于当前运行、安装或路由合同。

## Verification Gate

每项 Acceptance 必须映射到真实命令、完整退出码和可定位 Evidence。允许的完成状态为：

```text
pass | partial | blocked | unverified | waived_by_user
```

Build、Lint、Typecheck、Test 或其他必要验证任一失败时，不得写 `pass`。cache、计划、checklist、AI 自评、Worker 自报或孤立的 `exit 0` 都不能替代 Acceptance–Evidence 映射。

## 建议验证

```bash
python3 scripts/validate_skills.py
python3 scripts/run_skill_map_consistency_selftest.py
python3 scripts/run_prompt_pack_selftest.py
python3 scripts/run_route_engine_selftest.py
python3 scripts/run_verification_gate_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/run_strong_model_wizard_residual_selftest.py
python3 scripts/run_all_checks.py --mode quick
```
