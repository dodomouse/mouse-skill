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
  `CheckSpec` 和 14 种计划摘要。仅在镜像尚未包含同规范检查时补入该检查；命令、独立超时、
  并发属性、资源分类或顺序出现差异都会阻断，不复制完整检查列表。
- `healthcheck_canonical_entry.py`：确定性核对固定的入口文档、CI、行为测试、测试清单与兼容调用；
  `run_healthcheck_canonical_entry_selftest.py` 是对应短测，不拥有检查计划或调度逻辑。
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

- `.source` 文件是受保护生成脚本的 UTF-8 source of truth；修改后必须运行对应的合法生成/同步
  检查。仓库内没有 `run_all_checks.py.source` 到 SafeNet 镜像的授权物化器，不得为此新增写入式
  copy/sync 工具或直接改写受保护镜像。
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
  context。force push 永久禁止。
- 运行时 foundation、schema、validator 与 adapter 不为目录整齐而注册成 Module。
