# Scripts

本目录保存 Mouse Skill 的确定性生成、验证、安装辅助和安全边界脚本。普通技术分析与实现由
原生强 Agent 模型完成；Direct Execution 不因这些脚本创建计划、task id 或 runtime artifact。

## 主验证入口

- `run_all_checks.py`：canonical 本地检查编排。
- `run_all_checks_protected.py`：Windows SafeNet-compatible launcher；不放宽检查与超时。
- `validate_skills.py`：discoverable Skill 结构验证。
- `validate_internal_modules.py`：8 个 lazy internal Module 结构与 Registry 验证。
- `validate_skill_capabilities.py`：capability schema、路径、marker 与同步验证。
- `wuyong_skill_versions.py`：公开版本 Registry 与 `VERSION` 一致性。
- `build_internal_module_registry.py`：生成/检查内部 Module Registry 投影。
- `build_skill_capability_registry.py`：生成/检查公开 capability Registry 投影。
- `sync_skill_capabilities.py`：同步可确定生成的 capability 字段与 source hash。
- `run_gpt56_skill_consolidation_selftest.py`：public/internal 数量、alias、Direct 零开销和无悬空引用。
- `run_skill_slimming_selftest.py`：Wizard 六职责、Direct 零 Module 与保留安全能力。

## 当前能力入口

- Scope Lock：`wuyong-task-wizard/internal-runtime/scope-lock/`。
- Policy：`wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/`。
- Verification：`wuyong-task-wizard/internal-modules/wuyong-verification-gate/`，复用
  `internal-runtime/test-evidence/` 与 `internal-runtime/verification/`。
- Workflow：`wuyong-workflow-runtime/`。
- Snapshot/resume：`wuyong-task-wizard/internal-modules/wuyong-task-context/`。
- Artifact/trace/claim/source/correction proposal：
  `wuyong-task-wizard/internal-modules/wuyong-artifact-provenance/`。
- Runtime foundation 与 execution adapter：`wuyong-task-wizard/internal-runtime/` 下未注册 package。
- Skill/version maintenance：`wuyong-task-wizard/internal-modules/wuyong-skill-maintenance/`。
- Code/Business Map：`wuyong-code-map/` 与 `wuyong-business-map/`。

## 关键专项测试

- `run_wizard_scope_lock_selftest.py`：Dirty Patch、expected paths/roots、no-touch、diff 与 expansion。
- `run_verification_gate_selftest.py`：Acceptance/evidence/oracle/scope/review completion。
- `run_task_context_selftest.py`：project-local snapshot、CAS、resume、secure storage。
- `run_code_map_static_graph_builder_selftest.py`：静态图谱与 Verification Gate integration。
- Code Map 自测：`wuyong-code-map/scripts/self-test.*`。
- Business Map 自测：`wuyong-business-map/scripts/self-test.*`。
- Artifact Provenance 自测：
  `wuyong-task-wizard/internal-modules/wuyong-artifact-provenance/scripts/selftest.py`。
- Skill Maintenance 自测：
  `wuyong-task-wizard/internal-modules/wuyong-skill-maintenance/scripts/selftest.py`。
- `run_activation_parser_selftest.py`：集中 legacy alias normalization；不得加载旧组件。

测试应记录真实 exit code 与 skip。当前平台不能执行另一平台专项行为时，只运行静态/fixture
覆盖并报告 `SKIP`，不得写成 `PASS`。

## 生成与保护规则

- `.source` 文件是受保护生成脚本的 UTF-8 source of truth；修改后必须运行相应生成/同步检查。
- 自动生成的 Registry 只投影 source-of-truth，不反向覆盖版本、路径或能力合同。
- root activation parser 是 normalization 的唯一实现；packaged parser 只委派该 canonical
  implementation。旧 habit/loop/check-version 只返回集中 normalization 结果，不创建 artifact
  或第二套生命周期。
- 任何脚本都不得自行 commit、push、publish、写 credential，或把 raw evidence 写入 Markdown
  context。force push 永久禁止。
- 运行时 foundation、schema、validator 与 adapter 不为目录整齐而注册成 Module。
