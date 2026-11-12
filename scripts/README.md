# Scripts

本目录保存 Mouse Skill 的确定性生成、验证、安装辅助和安全边界脚本。普通技术分析与实现由
原生强 Agent 模型完成；Direct Execution 不因这些脚本创建计划、task id 或 runtime artifact。

## 主验证入口

- `run_all_checks.py.source`：人工维护的检查计划与编排权威源码（authored source of truth），也是
  POSIX/Linux/macOS 正式入口；通过 `python3 scripts/run_all_checks.py.source ...` 执行。
- `run_all_checks.py`：内部 SafeNet 受保护执行镜像；继续独占受保护路径中的检查执行、状态分类和
  结果摘要，不是第二份人工维护的编排源码，也不是独立的用户正式入口。
- `run_all_checks_protected.py`：Windows SafeNet 正式入口；命令行（CLI）固定委派
  `run_all_checks_effective_protected.py`，不接受调用方扩展检查，也不放宽检查与超时。
- `protected_healthcheck_plan.py`：以固定的规范化换行后的 UTF-8 整文件 SHA-256 绑定权威源码，
  并在读取前后复核；同时
  只读解析源码中唯一的静态抽象语法树（AST）literal，从中取得唯一 Decision Graph 完整
  `CheckSpec` 和 14 种计划摘要。仅在镜像尚未包含同规范检查时补入该检查；命令、三平台命令、
  独立超时、并发属性、资源分类、必需性、适用平台、警告策略或顺序出现差异都会阻断，不复制完整检查列表。
- `healthcheck_canonical_entry.py`：确定性核对固定的入口文档、CI、行为测试、测试清单与兼容调用；
  `run_healthcheck_canonical_entry_selftest.py` 是对应短测，不拥有检查计划或调度逻辑。
- `validate_skills.py`：discoverable Skill 结构验证。
- `validate_internal_modules.py`：7 个 lazy internal Module 结构与 Registry 验证。
- `source_pair_consistency.py`：只读核对全部已跟踪 `.source` 与其同名文件的逻辑字节一致；有意不同的
  成对文件登记在 `registry/source-pair-exemptions.json` 并写明原因，未登记的差异直接失败。
- `validate_skill_capabilities_source_adapter.py.source`：预载 canonical capability 库后复用既有 CLI，
  执行 schema、路径、marker 与同步验证；受保护旧 CLI 不再作为正式入口。
- `wuyong_skill_versions.py`：公开版本 Registry 与 `VERSION` 一致性。
- `build_internal_module_registry.py`：生成/检查内部 Module Registry 投影。
- `build_skill_capability_registry.py`：生成/检查公开 capability Registry 投影。
- `build_skill_capability_registry_source_adapter.py.source`：在受保护 CLI 外壳内预载
  `skill_capability_lib.py.source`，确保正式检查使用当前权威 capability 语义，不复制 Registry 构建逻辑。
  Verification Runtime 只允许这个固定 `.source` 入口执行显式 `--check`，可选附加
  `--format json`；默认写模式、其他参数组合和旧受保护 builder 均拒绝。
- `sync_wizard_routing_runtime.py.source`：负责 Route 引擎的两个运行副本、内部 Module loader、
  Wizard Session Store、Wizard 自测、Verification Runtime、Verification Gate Core、并发激活回归、Archify 配套副本安装器及其两份入口回归和对应 Windows 安装回归的十二个固定投影；默认 `--check`，
  维护者必须显式使用 `--write` 才会物化，且不接受外部路径。
- `sync_protected_healthcheck_runtime.py.source`：只负责十一个固定的 SafeNet 健康检查投影；Windows
  原位写入并复核文件身份、属性和逻辑字节。当前进程的受控写入失败只使用本次内存中采集的原始目标字节回滚；
  已存在或异常中断留下的事务不自动信任，`--write`、只读 `--check` 与正式检查都会明确阻断并要求人工处理。
  当前环境旧版临时目录中的同仓库事务也会被识别并阻断。正式检查执行前还会复核十一个投影完全一致。
- `sync_skill_capabilities_source_adapter.py.source`：预载 canonical capability 库后，同步可确定生成的
  capability 字段与 source hash。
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

- `skill-map.md` 由 `py -3 scripts/build_skill_map.py --write` 从公开 Skill 与内部 Module 注册表生成；
  提交前使用同一入口的 `--check` 复核，不手工修改该投影。
- `.source` 文件是受保护生成脚本的 UTF-8 事实源；修改后必须运行对应的固定生成/同步检查，
  不得直接改写受保护镜像，也不得用调用方路径扩张固定映射。固定同步工具之外的成对文件由
  `source_pair_consistency.py` 统一核对，改动任一侧后须同步另一侧。
- 修改 `wuyong_route_engine.py.source`、`internal_module_loader.py.source`、并发激活回归、
  `verification_runtime.py.source`、`install_archify_companion.py.source` 或 Windows 安装回归后，使用
  `py -3 -X utf8 -B scripts/sync_wizard_routing_runtime.py.source --write` 物化固定运行副本，再用
  同命令的 `--check` 模式复核。该入口不处理 `run_all_checks.py`，也不是通用文件复制工具。
- 修改健康检查编排、受保护计划适配器或其回归后，使用
  `py -3 -X utf8 -B scripts/sync_protected_healthcheck_runtime.py.source --write` 物化十一个固定投影，
  再用 `--check` 复核；安装器只执行只读检查，不会自行物化。
- 受保护健康检查（protected healthcheck）启动前以 sidecar 内固定的上述 SHA-256 绑定权威源码
  并在读取前后复核，同时只读解析源码内唯一的静态 AST literal，再据该 source-owned literal
  校验受保护基础/生效计划摘要；不导入或执行 `.source`。任一摘要、节点规范或顺序出现未授权
  差异时，在执行检查前失败即阻断（fail closed）；未来镜像已经包含规范完全一致的
  `decision-graph-selftest` 时，兼容补充自动不执行（no-op）。
- 两条正式入口都保留 300 秒全局默认；Decision Graph 的 600 秒预算只存在于源码拥有的单项
  `CheckSpec`。Windows wrapper 不再注入更宽的全局超时，显式命令行或环境参数仍原样传递。
- 自动生成的 Registry 只投影 source-of-truth，不反向覆盖版本、路径或能力合同。
- root activation parser 是 normalization 的唯一实现；packaged parser 只委派该 canonical
  implementation。旧 habit/loop/check-version 只返回集中 normalization 结果，不创建 artifact
  或第二套生命周期。
- 任何脚本都不得自行 commit、push、publish、写 credential，或把 raw evidence 写入 Markdown
  context。force push 与 PR 创建分别要求当前用户明确授权。
- 运行时 foundation、schema、validator 与 adapter 不为目录整齐而注册成 Module。
