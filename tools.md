# Tools

本目录只列当前确定性入口；字段级合同以对应 schema/README 为准。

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
task id 或 Managed state；每次激活的通用归档由
`wuyong-task-wizard/internal-runtime/session-store/` 负责。

## 领域与外部适配

- Code Map：`wuyong-code-map/scripts/`
- Business Map：`wuyong-business-map/scripts/`
- 浏览器：`wuyong-task-wizard/internal-runtime/browser/moli_browser.py`（受管 Moli；不可用时回退已授权宿主浏览器）
- Diagram Designer：`wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/`
- Archify 新图默认绘制与交付入口：
  `wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/run_bundled_archify.py`
- Archify 旧快照兼容校验库：
  `wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/bundled_archify_entrypoint.py`
- Archify 配套副本安装器事实源：`wuyong-task-wizard/scripts/install_archify_companion.py.source`；
  固定运行投影：`wuyong-task-wizard/scripts/install_archify_companion.py`
- Archify 固定快照更新器：`scripts/update_archify_snapshot.py`
- Skill Maintenance/version audit：
  `wuyong-task-wizard/internal-modules/wuyong-skill-maintenance/scripts/check_versions.py`
- CLI-Anything：固定版本的 harness 资源随 Wizard 合入
  `wuyong-task-wizard/internal-runtime/cli-anything-integration/`，入口为 `operations.py`；
  外置 Codex Skill 由标准安装核对，来源记录在 `EXTERNAL_SKILLS.md`。
- GitHub CLI：命令为 `gh`；默认只做定向只读查询，任何 issue/release/publish 等外部写入必须
  先通过 Policy 和当前用户显式授权；创建 PR 需要独立的当前用户明确授权。
- CodexMgr：现有 `codexmgr/` 是明确 `no_touch` 的外部管理服务；只处理本地进程、队列和
  metadata，不执行 shell、Git、浏览器、commit、push 或 publish。

明确绘图意图命中后，`run_bundled_archify.py` 是新图默认绘制与交付入口。它通过 Provider Hub
解析受管理的 Archify 运行位置并兼容旧 `.wuyong-third-party/archify`，不读取仓库快照，也不搜索
`PATH`；显式可执行文件或根目录配置只在受管理候选完全不存在时作为开发覆盖。入口以参数列表调用
Archify 的公开命令行接口。DiagramSpec（图形规格）校验、按稳定 ID 修改和旧本地渲染器
只保留为内部检查或明确兼容工具，不能在 Archify 已经开始执行后掩盖失败。仓库保留完整上游工作
树，但运行时不导入 Archify 内部模块，也不恢复已经退役的启动桥接、适配器或门面合同。

仓库内完整快照由 `scripts/update_archify_snapshot.py` 校验和更新，用于离线审计和兼容回归；标准安装由
Provider Manager 按激活锁下载固定提交归档，并安装到实际 Skill 根下的 `.wuyong-third-party/archify`。Node.js 18 或更高版本是运行要求，Chrome/Chromium 仅在执行
`visual-check` 时需要。默认入口、固定快照解析与安装行为分别由
`selftests/test_run_bundled_archify.py` 和 `selftests/test_bundled_archify_entrypoint.py` 覆盖；这些
测试不等同于真实图形输出的人工视觉验收。

## 仓库维护

- `python3 scripts/validate_skills.py`
- `python3 scripts/wuyong_skill_versions.py verify`
- `python3 scripts/validate_skill_capabilities_source_adapter.py.source --schema --sync`
- `python3 scripts/build_internal_module_registry.py --check`
- `python3 scripts/source_pair_consistency.py`
- `python3 scripts/build_skill_capability_registry_source_adapter.py.source --check`
- `python3 scripts/docs_list.py`
- POSIX/Linux/macOS：`python3 scripts/run_all_checks.py.source <canonical args>`
- Windows SafeNet 环境：`py -3 scripts/run_all_checks_protected.py <canonical args>`

`safe_commit.py` 是显式文件提交辅助脚本，不是 Wizard 发布入口。用户当前指令明确要求 commit/push
时，Wizard 直接使用原生 `git add`、`git commit`、`git push`，不在发布动作中补跑验证、Scope、review
或测试；force push 与 PR 创建分别要求当前用户明确授权。
Codex TUI `Ctrl+T` 检查使用 `scripts/codex_tui_keymap_guard.py --format json`；安装器默认只查
不改配置。
