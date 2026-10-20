# Tools

本目录只列当前确定性入口；字段级合同以对应 schema/README 为准。

## Harness² 基准实验

- 独立工具：`python scripts/harness2_tool.py status`。
- 完整快照核验：`python scripts/update_harness2_snapshot.py verify`。
- 无模型 Demo：`python scripts/harness2_tool.py --workspace <experiment-dir> demo -- --k 2`。
- Windows WSL：在动作前添加 `--runtime wsl --wsl-distro Ubuntu-24.04`。
- 原版实验：`experiment` 顺序调用 run、judge、report，三个阶段也可分别运行；参数与费用边界见
  `wuyong-task-wizard/references/harness2-experiments.md`。

源码在 `3rd-project/harness2/` 保持完整固定快照；实验依赖和结果写入独立目录。
Wizard 按明确实验意图调用，普通任务不启动。独立安装使用 `--target-root <new-dir> install`，
普通 Skill copy 安装需设置 `HARNESS2_TOOL_ROOT`，不改动必需 Provider 安装事务。

## 核心检查

- Scope Lock：`wuyong-task-wizard/internal-runtime/scope-lock/scope_guard.py`
- Policy：`wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/scripts/policy_engine.py`
- Verification：`wuyong-task-wizard/internal-modules/wuyong-verification-gate/scripts/`

Scope Lock 从真实工作区记录任务基线：Git worktree 使用 Git-native evidence，普通目录使用
递归 filesystem evidence；结束时以 Session 绑定模式的 actual diff 检测工作区边界、明确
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
- Diagram Designer：`wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/`
- Archify 新图默认绘制与交付入口：
  `wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/run_bundled_archify.py`
- Archify 内部运行位置解析库：
  `wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/bundled_archify_entrypoint.py`
- Archify 配套副本安装器事实源：`wuyong-task-wizard/scripts/install_archify_companion.py.source`；
  固定运行投影：`wuyong-task-wizard/scripts/install_archify_companion.py`
- Archify 固定快照更新器：`scripts/update_archify_snapshot.py`
- Skill Maintenance/version audit：
  `wuyong-task-wizard/internal-modules/wuyong-skill-maintenance/scripts/check_versions.py`
- CLI-Anything：可选外部 CLI 适配来源记录在 `EXTERNAL_SKILLS.md`；本仓不 vendor、不自动安装，
  仅在宿主已提供对应能力且当前任务需要时使用。
- GitHub CLI：命令为 `gh`；默认只做定向只读查询，任何 issue/release/publish 等外部写入必须
  先通过 Policy 和当前用户显式授权，创建 PR 永久阻断。
- CodexMgr：现有 `codexmgr/` 是明确 `no_touch` 的外部管理服务；只处理本地进程、队列和
  metadata，不执行 shell、Git、浏览器、commit、push 或 publish。

明确绘图意图命中后，`run_bundled_archify.py` 是新图默认绘制与交付入口。它优先尊重显式可执行
文件或根目录配置；未配置时复用内部解析库，选择经校验的仓库快照或随 Wizard 安装的配套副本，
再以参数列表调用 Archify 的公开命令行接口。DiagramSpec（图形规格）校验、按稳定 ID 修改和旧本地渲染器
只保留为内部检查或明确兼容工具，不能在 Archify 已经开始执行后掩盖失败。仓库保留完整上游工作
树，但运行时不导入 Archify 内部模块，也不恢复已经退役的启动桥接、适配器或门面合同。

第三方工程快照由 `scripts/update_archify_snapshot.py` 校验和更新；安装器把它放入实际 Skill 根下的
`.wuyong-third-party/archify`。Node.js 18 或更高版本是运行要求，Chrome/Chromium 仅在执行
`visual-check` 时需要。默认入口、固定快照解析与安装行为分别由
`selftests/test_run_bundled_archify.py` 和 `selftests/test_bundled_archify_entrypoint.py` 覆盖；这些
测试不等同于真实图形输出的人工视觉验收。

## 仓库维护

- `python3 scripts/validate_skills.py`
- `python3 scripts/wuyong_skill_versions.py verify`
- `python3 scripts/validate_skill_capabilities_source_adapter.py.source --schema --sync`
- `python3 scripts/build_internal_module_registry.py --check`
- `python3 scripts/build_skill_capability_registry_source_adapter.py.source --check`
- `python3 scripts/docs_list.py`
- POSIX/Linux/macOS：`python3 scripts/run_all_checks.py.source <canonical args>`
- Windows SafeNet 环境：`py -3 scripts/run_all_checks_protected.py <canonical args>`

`safe_commit.py` 是显式文件提交辅助脚本，不是 Wizard 发布入口。用户当前指令明确要求 commit/push
时，Wizard 直接使用原生 `git add`、`git commit`、`git push`，不在发布动作中补跑验证、Scope、review
或测试；force push 仍永久禁止。
Codex TUI `Ctrl+T` 检查使用 `scripts/codex_tui_keymap_guard.py --format json`；安装器默认只查
不改配置。
