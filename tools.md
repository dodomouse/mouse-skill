# Tools

本目录只列当前确定性入口；字段级合同以对应 schema/README 为准。

## 核心门禁

- Scope Lock：`wuyong-task-wizard/internal-runtime/scope-lock/scope_guard.py`
- Policy：`wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/scripts/policy_engine.py`
- Verification：`wuyong-task-wizard/internal-modules/wuyong-verification-gate/scripts/`

Scope Lock 从真实 Git 工作区记录任务基线，并在结束时以 actual diff 检测仓库边界、明确
`no_touch` 与无关修改；Dirty 状态和初始 expected paths 不拥有写入审批权。Policy 返回
`allow|block|needs_user_decision`，普通本地可逆工程动作默认 `allow`；Verification 记录真实命令、
oracle、输出完整性、风险相关 mapping 和最终 scope compliance。

## Managed Workflow

- Workflow：`wuyong-workflow-runtime/scripts/workflow_orchestrator.py`
- Task Context：`wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py`
- Runtime foundation package：`wuyong-task-wizard/internal-runtime/foundation/`
- Execution adapter package：`wuyong-task-wizard/internal-runtime/execution-adapter/`
- Artifact Provenance：`wuyong-task-wizard/internal-modules/wuyong-artifact-provenance/`

这些入口只在 admission、resume 或显式持久化时使用。Direct Execution 不加载它们，也不创建
task id、context 或 artifact。

## 领域与外部适配

- Code Map：`wuyong-code-map/scripts/`
- Business Map：`wuyong-business-map/scripts/`
- Chrome Access：`wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/`
- Diagram public activation bridge：`wuyong-task-wizard/scripts/diagram_activation_bridge.py`
- Diagram Capability facade：
  `wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/diagram_capability.py`
- Archify CLI adapter：
  `wuyong-task-wizard/internal-modules/wuyong-diagram-designer/adapters/archify_adapter.py`
- Diagram legacy compatibility：`wuyong-task-wizard/internal-modules/wuyong-diagram-designer/compatibility/`
  与同 Module 的旧 `render_diagram.py`、`validate_diagram.py`、`patch_diagram.py`
- Skill Maintenance/version audit：
  `wuyong-task-wizard/internal-modules/wuyong-skill-maintenance/scripts/check_versions.py`
- CLI-Anything：可选外部 CLI 适配来源记录在 `EXTERNAL_SKILLS.md`；本仓不 vendor、不自动安装，
  仅在宿主已提供对应能力且当前任务需要时使用。
- GitHub CLI：命令为 `gh`；默认只做定向只读查询，任何 issue/release/publish 等外部写入必须
  先通过 Policy 和当前用户显式授权，创建 PR 永久阻断。
- CodexMgr：现有 `codexmgr/` 是明确 `no_touch` 的外部控制面；只处理本地进程、队列和
  metadata，不执行 shell、Git、浏览器、commit、push 或 publish。

Diagram Capability 只在 diagram route 命中后发现已配置的独立 Archify 安装，并以 argv list 调用
其公开 CLI；本仓不 vendor、不自动安装或 import Archify internals。常规 adapter/capability/verification
selftests 位于该 Module 的 `selftests/`，真实 Archify E2E 由 `selftests/run_archify_e2e.py` 显式 opt-in。
真实 Agent 向前调用冒烟由 `selftests/run_agent_forward_smoke.py --live-agent-smoke` 显式 opt-in；它验证
宿主 Agent 到公开 facade/adapter 的调用链，不替代完整 Archify E2E 或 Verification Gate。
Archify engine receipt 不是 mouse-skill task PASS，legacy renderer 也不是默认 engine。

## 仓库维护

- `python3 scripts/validate_skills.py`
- `python3 scripts/wuyong_skill_versions.py verify`
- `python3 scripts/validate_skill_capabilities.py --schema --sync`
- `python3 scripts/build_internal_module_registry.py --check`
- `python3 scripts/build_skill_capability_registry.py --check`
- `python3 scripts/docs_list.py`
- POSIX/Linux/macOS：`python3 scripts/run_all_checks.py.source <canonical args>`
- Windows SafeNet 环境：`py -3 scripts/run_all_checks_protected.py <canonical args>`

`safe_commit.py` 只提交显式文件；commit/push 仍要求用户当前指令授权，force push 永久禁止。
Codex TUI `Ctrl+T` 检查使用 `scripts/codex_tui_keymap_guard.py --format json`；安装器默认只查
不改配置。
