# 工程地图变更记录

本文件记录每次仓库变更对代码结构、代码逻辑和业务功能地图的影响。它是强制维护账本，
不是 release note，也不替代 Git 历史。

## 记录规则

每个仓库变更必须追加一条记录，并包含：

- 日期和提交引用；
- 实际变更范围；
- `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md` 的影响结论；
- 实际更新的地图文件；
- 验证命令和结果；
- 未更新某张地图时的具体理由。

提交引用可写最终 commit SHA、tag，或对尚未创建 commit 的同批变更写
`本次地图 bootstrap 提交（见 Git history）`，避免文档产生自引用 SHA 循环。

## 变更

### 2026-07-29 — Wizard 3.11 / Task Context 0.17 Windows canonical v4 安全存储

```yaml
commit: 尚未提交（用户未要求 commit）
scope_session: c2a79b3d3eda4b2ab55e426d278e7882
change_scope:
  - canonical v4 snapshot Windows 安全存储 adapter
  - project_context_snapshot 平台分派、CRLF 兼容和句柄生命周期
  - Windows junction/reparse、special-file、CAS 并发与原子替换回归
  - Task Context/Wizard 版本、capability、registry 与使用文档
map_impact:
  CODE_STRUCTURE_MAP.md:
    - 新增 windows_snapshot_storage.py 组件、依赖和平台分派事实
  CODE_LOGIC_MAP.md:
    - 新增 Windows verified-parent handle、reparse rejection、named mutex 与 handle-based atomic rename 链
  BUSINESS_FUNCTION_MAP.md:
    - F03 与 CurrentSnapshot 从 POSIX-only 扩展为 POSIX/Windows 平台原生 fail-closed 存储
verification:
  - py -3 test\test_project_context_snapshot.py
  - py -3 scripts\run_task_context_selftest.py
  - py -3 scripts\validate_skills.py
  - py -3 scripts\wuyong_skill_versions.py verify
  - py -3 scripts\validate_skill_capabilities.py
  - py -3 scripts\build_internal_module_registry.py --check
  - py -3 scripts\build_skill_capability_registry.py --check
  - py -3 scripts\run_all_checks_protected.py --mode quick
result:
  targeted: PASS（67 项 Task Context 测试通过，8 项 POSIX-only probe 按平台跳过；Task Context selftest PASS）
  registry_and_capability: PASS
  independent_security_review: NO FINDINGS
  quick_gate: FAIL（70 PASS / 2 SKIP / 3 FAIL）
  quick_gate_failures:
    - task-init-selftest：Windows symlink privilege WinError 1314，与本次快照 diff 无关
    - wizard-runtime-persistence-selftest：既有 workflow bridge 明确仍为 POSIX-only secure control-file reader
    - decision-gate-selftest：既有 stale-lock probe 返回 Decision state lock timeout
  scope_decision: 三项 quick failure 均不修改本次 canonical snapshot 路径，作为范围外既有 Windows 缺口记录
```

### 2026-07-28 — Wizard 3.10 新分支不可询问与 PR 创建永久阻断

```yaml
commit: 尚未提交（用户未要求 commit）
change_scope:
  - Wizard/README/AGENTS/cluster/prompt 的 Git 与发布授权合同
  - wuyong-task-wizard/internal-runtime/decision-gate/
  - wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/
  - scripts/{wuyong_route_engine.py,run_route_engine_selftest.py,run_git_policy_scope_selftest.py}
  - Wizard 与 Policy Enforcer 版本、capability、skill/internal registry
  - 三张工程地图与本 CHANGELOG
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - 只有用户当前指令显式要求创建新分支时才允许创建；commit、push、publish、PR、Worktree、隔离、并发或工具建议均不能推导授权。
  - 所有问题、选项、推荐、安全替代和提示都不得明示、暗示、建议、咨询创建或命名新分支；依赖新分支但缺少显式指令时直接 blocked。
  - Decision Gate 在创建 Session 前拒绝分支创建/命名问题及建议，不消耗用户交互次数。
  - Policy Enforcer 缺少从当前用户显式指令派生的 branch-creation-authorized 时硬阻断创建分支，不返回 needs_user_decision。
  - 创建 PR 永久禁止；Route Engine 和 Policy Enforcer 对 PR 创建请求直接 block，且不得转化为分支问题。既有 PR 的只读审查不受影响。
  - wuyong-task-wizard 版本升至 3.10；wuyong-policy-enforcer internal module 版本升至 0.9。
verification:
  - "python3 scripts/run_git_policy_scope_selftest.py：PASS。"
  - "python3 scripts/run_decision_gate_selftest.py：PASS。"
  - "python3 scripts/run_route_engine_selftest.py：PASS。"
  - "skill capability sync、8-skill registry 与 30-module registry 重建：PASS。"
  - "python3 scripts/run_all_checks.py --mode quick --format json --summary-only --progress never：74/75 PASS；唯一失败为任务前未修改的 wuyong-task-context macOS self-test，其本地受保护字节使 Windows installer 的 $env:USERPROFILE 固定文本检查失败。"
scope_decision: pre_verification_in_scope
verification_decision: focused_checks_passed_repository_quick_partial_due_preexisting_task_context_failure
map_notes:
  - "Wizard 与 Policy Enforcer 版本和执行支撑关系变化，故更新 CODE_STRUCTURE_MAP.md。"
  - "Decision question rejection、Route hard block、Policy token gate 和 Git/发布失败语义变化，故更新 CODE_LOGIC_MAP.md。"
  - "新分支不可询问与 PR 创建永久阻断是用户可见能力边界，故更新 BUSINESS_FUNCTION_MAP.md。"
```

### 2026-07-27 — Wizard 3.9 Decision、Scope 与 Task Compliance 合同修复

```yaml
commit: 尚未提交（用户明确禁止 commit）
change_scope:
  - wuyong-task-wizard/internal-runtime/decision-gate/
  - wuyong-task-wizard/internal-runtime/scope-lock/
  - wuyong-task-wizard/internal-modules/wuyong-codereview/
  - wuyong-task-wizard/internal-modules/wuyong-task-init/
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/{scope_guard.py,git_scope.py}
  - scripts/{wuyong_route_engine.py,run_*selftest.py}
  - test/test_wizard_scope_lock.py
  - Wizard 合同、版本、registry、根级导航与三张工程地图
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - Decision 交互预算绑定可信 task_interaction_id 和仓库身份；漏传 Session ID、改变 session_root 或调用方伪造计数都不能重置单任务 10 次上限。
  - Decision Session 支持 active、closed、expired、abandoned；锁只在持有进程不存在或租约过期且进程不可确认存活时原子回收。
  - Scope Contract v2 将业务 in_scope/out_of_scope 与 expected_write_paths、expected_write_roots、no_touch 路径边界分离，同时只读兼容 v1。
  - 可信已解决 Decision 回执可在首次产品写入前更新原 Scope Session；发生产品 Diff 后目标重解释和事后补授权均 fail closed。
  - 正式 Code Review 入口组合 Global Review 与 Task/Scope Compliance；Acceptance 和 Semantic Hunk 必须绑定同一 Scope Session、Verification context 与真实 task Diff。
  - Project Init 用 role 和 authoritySource 区分 Business Map 投影、用户维护权威输入与 proposal；基础初始化产物仍为五个。
verification:
  - "修改前 Python 3.11 full：146 PASS、5 SKIP、0 FAIL。"
  - "Decision Gate、Route Engine、Scope Lock、Task Compliance、正式 Code Review、Routing：全部 PASS。"
  - "Project Init E2E：37 PASS、0 FAIL、0 SKIP。"
  - "validate_skills、版本 verify、capability validate/sync、8-skill registry 与 30-module registry：PASS。"
  - "Python 3.11 quick：72 PASS、3 SKIP、0 FAIL。"
  - "Python 3.11 full 最终复跑：146 PASS、5 SKIP、0 FAIL。"
  - "SKIP 与修改前基线一致：未配置 Chrome access、未安装可选 CodexMgr fastapi 测试依赖、当前 macOS 不执行 Windows installer。"
  - "Windows platform boundary、Scope Guard 部署副本同步与 Verification Gate 部署检查：PASS。"
verification_decision:
  repository_checks: PASS_WITH_BASELINE_SKIPS
  task_result: PARTIAL
  reason: 用户合同规定任何跳过均不得包装为 pass
map_notes:
  - "新增 task_bound_gate.py 和 review_bundle.py，故更新代码结构地图。"
  - "Decision 生命周期、Scope v2 更新链、双方向 Review 合并和证据绑定发生变化，故更新代码逻辑地图。"
  - "交互预算、任务符合度与术语权威模型属于用户可见能力边界，故更新业务功能地图。"
```

### 2026-07-27 — Wizard 3.8 初始范围 ignored Dirty File 精确豁免

```yaml
commit: 尚未提交
change_scope:
  - wuyong-task-wizard/internal-runtime/scope-lock/scope_guard.py
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/scope_guard.py
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/verification_runtime.py
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/verification_gate_core.py
  - test/test_wizard_scope_lock.py
  - scripts/verification_deployed_copy_check.py
  - wuyong-task-wizard/internal-runtime/scope-lock/README.md
  - wuyong-task-wizard/SKILL.md
  - wuyong-task-wizard/README.md
  - wuyong-task-wizard/VERSION
  - wuyong-task-wizard/skill.capability.json
  - wuyong-skill-versions.md
  - skill-map.md
  - registry/wuyong-skill-capabilities.json
  - docs/project-map/CODE_STRUCTURE_MAP.md
  - docs/project-map/CODE_LOGIC_MAP.md
  - docs/project-map/BUSINESS_FUNCTION_MAP.md
  - docs/project-map/CHANGELOG.md
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - 初始具体路径或递归 expected_write_roots 中，Session baseline kind 为 ignored 的旧文件仍默认按 unauthorized_preexisting_dirty_file 阻断。
  - 只有用户通过 authorize-dirty-waiver 接受当前完整内容，并形成 file、Acceptance、authorization reference、baseline/current fingerprint 绑定回执后，才可补足未预列 authorized_dirty_files 的授权。
  - 未预列 authorized_dirty_files 的补授权例外不适用于 tracked/untracked；初始范围外、no_touch、未知 Acceptance、非当前 Changed File、过期或伪造回执继续 fail closed。
  - ignored 文件不从监控中移除，仍进入 Changed Files、Scope Map、Acceptance、预算、task_diff_sha256 与 Verification。
  - stateless evaluate 不信任 payload 自报的 ignored 分类；Verification Runtime/Gate 只通过 same-process live audit capability 绑定该分类、waiver 与当前指纹。
  - Unicode NFC/NFD 等价路径统一比较，删除态使用 missing 指纹；no_touch 与内容变化继续 fail closed。
  - Runtime Foundation 中 scope_guard.py 是 canonical 实现的逐字部署副本。
verification:
  - "TDD RED：新增真实 Git ignored Dirty File 场景后，旧实现唯一失败为精确 waiver 无法解除初始范围阻断。"
  - "TDD GREEN：python3 test/test_wizard_scope_lock.py：PASS；覆盖默认阻断、live ignored waiver、删除态 missing 指纹、Unicode NFC/NFD no_touch、范围外/伪造 stateless payload fail closed。"
  - "Scope Guard internal selftest、runtime sync --check、Wizard Scope Lock wrapper selftest：PASS。"
  - "verification_deployed_copy_check.py、run_verification_gate_selftest.py：PASS；覆盖 live ignored 分类投影、same-process capability、caller-forged 分类/waiver 和投影篡改阻断。"
  - "版本、skill-map、capability schema/sync、生成 registry、trigger/routing、三张工程地图：PASS；Wizard SKILL.md 为硬上限 300 行。"
  - "Python 3.11 quick：72 PASS、3 SKIP、0 FAIL；SKIP 为未安装可选 CodexMgr API 测试依赖。"
  - "Python 3.11 full：146 PASS、5 SKIP、0 FAIL；额外 SKIP 为未配置 Chrome access E2E 与 macOS 上的 Windows installer 测试。"
  - "独立安全复审：stateless 伪造、Verification 断链、Unicode no_touch、删除态和 missing-reason 问题已关闭；无剩余 Critical/Important。"
scope_decision:
  status: in_scope
  changed_files: 18
  unmapped_files: 0
  out_of_scope_files: 0
  blocked_files: 0
verification_decision:
  status: PASS
  waived_by_user: false
  failed_checks: 0
map_notes:
  - "没有增加、删除、移动文件或改变模块拓扑；CODE_STRUCTURE_MAP.md 仅同步 Wizard 3.8 版本事实。"
```

### 2026-07-27 — Wizard 3.7 关键决策与任务范围符合度

```yaml
commit: 尚未提交（用户明确禁止 commit）
change_scope:
  - README.md
  - AGENTS.md
  - WUYONG_SKILL_CLUSTER.md
  - skill-map.md
  - wuyong-skill-versions.md
  - wuyong-task-wizard/SKILL.md
  - wuyong-task-wizard/README.md
  - wuyong-task-wizard/VERSION
  - wuyong-task-wizard/skill.capability.json
  - wuyong-task-wizard/references/
  - wuyong-task-wizard/internal-runtime/decision-gate/
  - wuyong-task-wizard/internal-runtime/scope-lock/
  - wuyong-task-wizard/internal-runtime/verification/
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/scope_guard.py
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/git_scope.py
  - wuyong-task-wizard/internal-modules/wuyong-codereview/
  - wuyong-task-wizard/internal-modules/wuyong-task-init/
  - wuyong-task-wizard/internal-modules/wuyong-vertical-slice-planner/
  - wuyong-task-wizard/internal-modules/wuyong-slice-contract/
  - wuyong-task-wizard/internal-modules/registry.json
  - registry/
  - scripts/
  - test/
  - docs/project-map/
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - Wizard 从 3.6 升为 3.7；discoverable Skill 保持 8，唯一公开任务入口不变，internal Module 保持 30。
  - Decision Gate 是 internal-runtime；普通任务零交互，第 1–10 次关键问题允许，第 11 次确定性阻断，且不复用 workflow max_iterations。
  - Scope Contract 向后兼容增加主要产物、in/out scope、约束、假设和决定摘要；Hash 与 Verification 自然绑定全部字段。
  - Task / Scope Compliance Review 与全局系统风险 Review 独立，Acceptance 缺失、额外行为、同文件夹带修改或范围外变更不能被另一方向通过掩盖。
  - project-init 仅投影已有统一术语和重要决策入口，不建立平行知识源、不创建空术语/ADR、不增加第六个强制产物。
  - 大任务切片记录依赖、演示/验证、业务价值和集成 owner；普通小任务不加载完整协议。
  - Runtime Foundation 中两份 Scope Guard 文件仅为 canonical 实现的必要逐字部署副本，
    由 sync_scope_guard_runtime.py 生成并做 SHA-256 一致性检查，不构成独立实现。
verification:
  - "Decision Gate、Route Engine、project-init routing、routing consistency、strong-model residual：PASS；Decision 1–10/第 11 次、证据字段、去重、临时 Session 与 max_iterations 隔离均由确定性自测覆盖。"
  - "Task / Scope Compliance：12 个固定 fixture 与多组 adversarial PASS；覆盖九类 finding、合同/audit/hunk 缺口 INCONCLUSIVE、out_of_scope glob、双 Review 仅双 PASS 可 PASS。"
  - "project-init E2E 与模块自测：36/36 PASS、0 failed、0 skipped；五产物、术语/决策投影、AGENTS 字节保真、freshness、未授权和幂等均覆盖。"
  - "Scope Lock、Verification deployed runtime、Scope Guard runtime sync：PASS；跨 session_root 单 active Session、扩围写前授权与部署副本 SHA-256 一致。"
  - "Wizard、codereview、vertical-slice-planner、slice-contract 模块自测：PASS；Wizard SKILL.md 为 300 行。"
  - "版本、capability sync/validate、skill/internal registry、trigger、routing、skill-map：PASS；8 discoverable Skills、30 internal Modules、唯一 public_entry=wuyong-task-wizard。"
  - "Python 3.11 quick：72 PASS、3 SKIP、0 FAIL；3 个 SKIP 为未安装可选 CodexMgr FastAPI 测试依赖，与修改前基线相同。"
  - "Python 3.11 full：146 PASS、5 SKIP、0 FAIL；除上述 3 项外，Chrome E2E 未配置显式开关/URL、Windows installer 在 macOS 跳过，与修改前基线相同。"
  - "validate_skills：0 error；仅 32 个 PowerShell 语法检查因当前 macOS 无 pwsh/powershell 而明确 WARN。"
  - "独立 fresh-minimal Decision/Scope、Compliance、Project Init、路由/公开边界和最终范围复审：均 CLEAN，无 blocker/high/medium。"
  - "git diff --check：PASS；最终 Scope audit 以实际 Changed Files 和 A1–A7 mapping 收口。"
scope_decision: in_scope
verification_decision: pass
```

### 2026-07-27 — Wizard 3.6 项目初始化编排

```yaml
commit: 尚未提交
change_scope:
  - README.md
  - WUYONG_SKILL_CLUSTER.md
  - wuyong-skill-versions.md
  - skill-map.md
  - wuyong-task-wizard/SKILL.md
  - wuyong-task-wizard/README.md
  - wuyong-task-wizard/VERSION
  - wuyong-task-wizard/skill.capability.json
  - wuyong-task-wizard/internal-modules/registry.json
  - wuyong-task-wizard/internal-modules/wuyong-task-init/
  - wuyong-task-wizard/references/internal-skill-coverage.md
  - wuyong-task-wizard/references/routing-matrix.md
  - wuyong-task-wizard/scripts/internal_module_loader.py
  - prompt-packs/agent-friendly-project.md
  - registry/wuyong-skill-capabilities.json
  - registry/wuyong-internal-module-capabilities.json
  - registry/wuyong-internal-module-capabilities.json.source
  - scripts/run_all_checks.py
  - scripts/wuyong_route_engine.py
  - scripts/run_project_init_routing_selftest.py
  - scripts/run_internal_module_routing_selftest.py
  - scripts/run_routing_consistency_selftest.py
  - scripts/run_skill_slimming_selftest.py
  - scripts/audit_skill_cluster.py
  - test/test_skill_function_contracts.py
  - docs/project-map/
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - README.md
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - wuyong-task-wizard 从 3.5 升为 3.6；discoverable Skill 数量保持 8，唯一公开任务入口不变。
  - internal module 数量从 29 增为 30；wuyong-task-init 只由 Wizard 的 project-init route 按需加载，不成为公开 Skill 或菜单项。
  - project-init 把用户目标归一化为 initialize、refresh 或 validate；普通 Bug、功能、测试、构建、只读分析、单独 code-map/business-map 请求不触发。
  - initialize 建立五个项目级配置；refresh 按目标刷新；validate 只读检查结构、引用、新鲜度、范围建议、命令、验证和 Agent 说明。
  - refresh 只更新显式 target 并保留其余 ownership；strict validation 拒绝嵌套错型、未知字段和无证据 verified 声明。
  - freshness 绑定 revision、模块版本、命令/验证来源、Code Map、Business Map 和 AGENTS 受管理段；stale/partial 不得伪装 pass。
  - wuyong-task-init 组合 wuyong-code-map 与 wuyong-business-map 的既有合同；Business Map bootstrap 动态读取权威模板和 source 枚举，不复制图谱、知识格式或字段副本。
  - Code Map 空图谱不能成为 ready；Business Map 的空 source/claim/node 或 review-required gap 保持 partial。
  - AGENTS.md 只绑定受管理段；标记外用户内容保留且可独立修改，受管理段损坏 fail closed。
  - 项目目录、.code-map、业务知识根和 AGENTS.md 受管理区域分别要求写入授权；项目画像、scope policy、地图、知识候选和 freshness 不授予当前或未来写权限。
  - agent-friendly prompt pack 继续保留 explicit optional gate、scaffold-authorized、写入授权、不自动 git init、不自动 commit / push、不创建 PR 自测合同。
verification:
  - "Python 3.9.6 与 Python 3.11.15（无 PyYAML）task-init E2E：24/24 PASS，0 failed，0 skipped；bundled examples 均可由 stdlib JSON 解析并通过对应 schema。"
  - "路径安全负向：Business Map root 与源码/测试/敏感路径重叠时零写；项目输入 symlink 在读取前阻断且外部 sentinel 不泄露。"
  - "Provider 副作用：恶意 PYTHONPYCACHEPREFIX 输入下 Code Map / Business Map 源码树新增 pyc 数为 0。"
  - "python3 scripts/run_project_init_routing_selftest.py：PASS；初始化、刷新、检查正向与普通任务/code-map/business-map 负向路由均通过。"
  - "版本、capability、skill/internal registry、trigger、routing consistency：全部 PASS；8 skills，30 modules。"
  - "Wizard、Code Map full flow、Business Map selftest：全部 PASS。"
  - "Python 3.11 quick：70 PASS，3 SKIP，0 FAIL；CodexMgr web-localonly/api-test-helpers/api-security 因未安装可选 fastapi test 依赖跳过，synthetic helper coverage 仍 PASS。"
  - "Python 3.11 full：144 PASS，5 SKIP，0 FAIL；除上述 3 项外，Chrome E2E 因未设置显式 E2E 开关/URL 跳过，Windows installer 因当前为 macOS 跳过。"
  - "git diff --check 与 JSON/Python 静态解析：PASS。"
scope_decision: pre_verification_in_scope
verification_decision: pass
```

### 2026-07-27 — Scope Guard 内容绑定用户决策治理

```yaml
commit: 尚未提交
change_scope:
  - wuyong-task-wizard/internal-runtime/scope-lock/
  - wuyong-task-wizard/internal-runtime/verification/
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/
  - scripts/
  - test/
  - registry/
  - docs/project-map/
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: not_applicable
accepted_contract:
  - expected_write_roots 是递归初始授权和监控根，但不能覆盖 no_touch。
  - 初始具体路径及递归根后代不消耗 unexpected module budget。
  - 用户接受任务前 Dirty File 当前内容时，由当前 Scope Session 签发绑定文件 baseline/current fingerprint 的正式 receipt。
  - receipt.task_diff_sha256 只保留签发 provenance；被 waiver 文件自身变化使 receipt 失效，其他合法任务文件仍由完整任务 Diff 独立审计。
  - Verification 只接受同进程 live Scope audit capability，拒绝 caller 预载或拼装 receipt，并只输出不含 raw patch 的精确 receipt 投影。
  - 有效 Dirty waiver 的最终结论固定为 waived_by_user，不得声称原 Patch preserved 或 Verification PASS。
verification:
  - "Scope Guard canonical selftest：PASS。"
  - "Wizard Scope Lock contract test：PASS。"
  - "Scope Guard runtime sync check：PASS。"
  - "Verification Gate selftest 与 deployed copy check：PASS。"
  - "Runtime Foundation self-test：7/7 PASS。"
  - "quick：68 PASS，3 个环境性 SKIP，0 FAIL。"
  - "full：142 PASS，5 个环境性 SKIP，0 FAIL。"
  - "独立 security review：无阻断 finding。"
scope_decision: waived_by_user
verification_decision: waived_by_user
```

### 2026-07-27 — 工程恢复别名与 Runtime assignment 修复

```yaml
commit: 尚未提交
change_scope:
  - wuyong-task-resume/
  - wuyong-task-wizard/
  - wuyong-workflow-runtime/
  - external-projects/
  - scripts/
  - test/
  - registry/
  - docs/project-map/
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - README.md
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - wuyong-task-wizard 仍是唯一公开任务执行入口。
  - wuyong-task-resume 是唯一公开工程任务恢复别名；它只读校验当前项目 canonical v4 snapshot，并归一化回 Wizard resume/preflight。
  - Foundation assignment identity 必须端到端绑定 spawn request、assignment、runtime identity 与 result reference，exact replay 幂等而 mismatch fail closed。
  - 已做 digest 完整性绑定的 legacy v2 snapshot 不直接改写；残留检查只对 digest 匹配、结构位置受限的精确退休路径提供窄兼容。
  - ralph-loop 默认是可选兼容依赖；只有显式选择时才执行严格依赖准入。
verification:
  - "工程恢复别名、assignment identity、legacy v2 residual 与可选依赖专项：PASS。"
  - "quick：68 PASS，3 个环境性 SKIP，0 FAIL。"
  - "full：142 PASS，5 个环境性 SKIP，0 FAIL。"
scope_decision: waived_by_user
verification_decision: waived_by_user
```

### 2026-07-27 — Managed Workflow project-local 单快照持久化

```yaml
commit: 尚未提交
change_scope:
  - wuyong-task-wizard/internal-modules/wuyong-task-context/
  - wuyong-task-wizard/internal-modules/registry.json
  - wuyong-task-wizard/internal-modules/module-versions.md
  - wuyong-workflow-runtime/
  - wuyong-skill-versions.md
  - test/test-manifest.json
  - docs/project-map/
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - Direct Execution 固定零持久化，不加载 Task Context，不创建 task number、codex_context、codex_artifact 或 snapshot。
  - 只有 Managed Workflow admission 返回 contract-required/full-runtime、task_persistence_required=true 且路径边界可写时才创建快照。
  - Direct/non-managed 与 Managed control-only 是仅有的成功 no-op；blocked 或 route-not-ok 是失败且零写，单纯 route 名称不构成写入授权。
  - workflow_wizard_bridge 的 checkpoint context 四参数 all-or-none；提供时新增 exact checkpoint admission v1，以 domain-separated canonical JSON SHA-256 绑定 project/root/task/route/slice/intent/admission v2 decision。
  - checkpoint driver v3 从 canonical state path、安全重读并验证的 state/admission 自动物化 workflow checkpoint binding v1，把 workflow/run/slice/status 绑定到 admission digest；`--workflow-binding` 仅是可选 exact 一致性审计输入，生产调用方无需手工拼装。
  - checkpoint driver 实际入口为 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/wizard_context_checkpoint.py；最小顺序是 bridge bound admission → canonical state path/bytes SHA-256 → route/admission/snapshot 输入 driver，binding 仅可选审计，更新 CAS revision/digest 必须成对提供。
  - driver 校验 route/admission/自动物化 binding/state 后才生成 ManagedCheckpointAuthorization；提供的可选 workflow binding 审计对象若不完全一致则 fail closed。
  - receipt 不可序列化/持久化并绑定 project/task/root/route/admission/workflow/run/slice/status/state；save_snapshot 拒绝任一跨 identity replay 或不一致。
  - save_snapshot(..., authorization=receipt) 拒绝缺失/非工厂 receipt、CLI/JSON/低层 direct save、non-managed snapshot 和 identity/status 不一致。
  - receipt 只是 fail-closed API discipline / accidental-misuse guard，不是同进程 tamper-resistant security capability；任意同进程 Python introspection/object.__setattr__ 属信任边界内并可能绕过封装。
  - 唯一 current snapshot 位于 <IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md。
  - canonical workflow state 项目相对路径为 codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json；顶层 workflow/run/slice 与 canonical path/bytes digest 经 binding/admission/snapshot/receipt 链校验，跨 project/task/route/slice/workflow/run/state namespace replay 失败且零写。
  - 每次 resume/list/validate 都以 O_NONBLOCK|O_NOFOLLOW anchored descriptor 重开 snapshot/state，读取前后复验 regular-file 类型、descriptor/path identity 和 size/mtime/ctime；state 另检查 16 MiB 并重算 SHA-256。
  - 首次保存 exclusive create，更新使用 revision + 完整 Markdown digest CAS，经验证和 fsync 后原子替换；不保留 backup/history。
  - snapshot 新写 schema 为 v4；legacy v3 只允许 resume/list/validate，继续写入必须使用新的 bound v1 admission、driver 自动物化 binding/v3 receipt 与 v3 revision/full-digest CAS，成功迁移为 v4。
  - v4 没有向下改写合同；回滚必须原样保留 v4 snapshot，并恢复或继续部署兼容 v4 读取的代码，禁止用旧 CLI、旧 schema 或覆盖写把 v4 降级为 v3。
  - Workflow Runtime 2.2 的 Linux/Windows agent-result-cache store/lookup fixture 是 Foundation 结果绑定字段与 verified_completion=false 合同的跨平台兼容回归，不是 Supervisor/control-plane 扩展。
  - domain-separated SHA-256 是无密钥完整性绑定，不是签名/HMAC，也不提供 nonce/freshness；不能单独认证整体输入改写者或拒绝同一 exact binding 的旧 packet，外部真实性需可信签名/attestation。
  - snapshot 只保存 bounded summary/control block 和 cleaned links；raw evidence 与 secret 不进入 Markdown context。
  - 完成态要求双重 authority：snapshot completed|closed 的 validation pass/completed、pending=[]、blockers=[]、acceptance 全 pass，与 workflow state closed_done/done 必须同时成立。
evidence_basis:
  - project_context_snapshot.py 的安全单快照实现
  - Wizard route/loader persistence contract
  - Task Context 0.16 与 Workflow Runtime 2.2 capability metadata
verification:
  - "managed-persistence-doc-sync-20：目标文件 git diff --check：PASS。"
  - "managed-persistence-doc-sync-20：python3 scripts/docs_list.py：PASS。"
  - "managed-persistence-doc-sync-20 未运行实现测试；实现行为由 root integration 验证。"
  - "hardening docs-only：python3 -m json.tool 双份 test manifest + cmp：PASS。"
  - "hardening docs-only：目标文件 git diff --check：PASS。"
  - "pre-hardening observation：python3 test/test_project_context_snapshot.py 曾 PASS（41/41），不能证明本次 hardening。"
  - "pre-hardening observation：route/internal routing/capability 检查曾 PASS，不能证明本次 hardening。"
  - "pre-hardening observation：python3 scripts/wuyong_skill_versions.py verify 曾因不属于本切片的未跟踪根目录 wuyong-task-resume 而 BLOCKED。"
  - "先前 hardening docs-only slice 未重跑实现测试；本次 checkpoint binding sync 已完成当前实现回归。"
  - "checkpoint binding sync：workflow admission contracts 17/17 PASS。"
  - "checkpoint binding sync：project context snapshot 61/61 PASS。"
  - "standard aggregation sync：61 项 project context snapshot 专项测试已由 scripts/run_task_context_selftest.py 接入 run_all_checks 的 task-context-selftest；17 项 workflow admission contracts 已由 scripts/run_workflow_runtime_selftest.py 接入 workflow-runtime-selftest。"
  - "checkpoint binding sync：wizard runtime persistence selftest PASS。"
  - "checkpoint binding sync：route engine 与 internal module routing selftest PASS。"
  - "derived binding sync：driver 从 canonical state/admission 自动物化 binding；matching --workflow-binding 仅作可选审计。"
  - "derived binding sync：双份 test manifest JSON 校验与 byte-for-byte parity PASS；登记路径 14 项全部存在。"
  - "derived binding sync：docs_list 与 docs-list selftest PASS（现有 missing front matter warnings 保留）。"
  - "derived binding sync：repository contracts 11760/11760 PASS。"
  - "derived binding sync：Wizard internal Test Evidence selftest 9/9 PASS。"
  - "final operational docs：python3 scripts/docs_list.py PASS（仅保留现有 missing front matter warnings）。"
  - "final operational docs：授权的 5 个 Markdown 文件 git diff --check PASS。"
hardening_implementation_verification: pass
verification_decision: pass
```

### 2026-07-26 — 工程地图 bootstrap

```yaml
commit: 本次地图 bootstrap 提交（见 Git history）
baseline_commit: 880ca1c8323436e9cb526d0f04750096721fc4a5
change_scope:
  - AGENTS.md
  - docs/project-map/README.md
  - docs/project-map/CODE_STRUCTURE_MAP.md
  - docs/project-map/CODE_LOGIC_MAP.md
  - docs/project-map/BUSINESS_FUNCTION_MAP.md
  - docs/project-map/CHANGELOG.md
map_impact:
  code_structure: created
  code_logic: created
  business_function: created
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - README.md
  - CHANGELOG.md
reason:
  - 建立全工程代码拓扑、执行逻辑和业务能力的长期 AI 导航。
  - 在 AGENTS.md 固化每次仓库变更的地图影响审查和同步要求。
evidence_basis:
  - 当前源码和 Git tracked file inventory
  - wuyong-skill-versions.md
  - wuyong-task-wizard/internal-modules/registry.json
  - README.md / AGENTS.md / WUYONG_SKILL_CLUSTER.md / skill-map.md
  - install scripts / run_all_checks.py / component contracts
verification:
  - "Markdown 相对链接检查：PASS（6 个文件，13 个链接）"
  - "git diff --check -- AGENTS.md docs/project-map：PASS"
  - "python3 scripts/wuyong_skill_versions.py verify：PASS（OK）"
  - "python3 scripts/run_strong_model_wizard_residual_selftest.py：PASS（1783 个可读文件）"
  - "python3 scripts/run_all_checks.py --mode quick --format json --summary-only --progress never：PASS（70/70）"
```

### 2026-07-26 — 独立 review 修正

```yaml
commit: 本次独立 review 修正提交（见 Git history）
reviewed_commit: 8e765b701c6221e89c15467e8f120aa07f1a62db
change_scope:
  - docs/project-map/CODE_STRUCTURE_MAP.md
  - docs/project-map/CODE_LOGIC_MAP.md
  - docs/project-map/BUSINESS_FUNCTION_MAP.md
  - docs/project-map/CHANGELOG.md
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_findings:
  - 把 Change Impact Review 和地图同步放到最终 Verification Gate 之前。
  - 把已授权的发布动作放到 Final Reporting 之前，使报告包含真实发布结果。
  - 明确 CodexMgr 前端可写 task queue metadata，但不能直接执行工程动作。
  - 为本修正提交建立独立地图变更记录，不与 bootstrap 记录混合。
  - 仅在存在仓库 Diff 时执行地图同步；只读任务不写地图或变更账本。
  - 使用 Scope Session 的本任务 actual_changed_files 分流，不把任务前 Dirty Patch 当作任务变更。
  - 仅在 Mouse Skill 本仓维护时同步本目录，其他目标仓库服从各自合同。
  - 只有 Verification decision=pass 才允许进入发布，非 PASS 直接 Final Reporting。
  - 统一 Managed Workflow 详细逻辑和业务场景与主生命周期的影响审查、地图同步和最终 Gate 顺序。
evidence_basis:
  - Wizard 和仓库的 Verification Gate / Final Reporting / Publish 合同
  - codexmgr/frontend/src/api/client.ts
  - codexmgr/frontend/src/components/TaskQueueModal.tsx
  - codexmgr/backend/codexmgr/app.py
  - 五轮独立 Codex commit review
review_resolution: 已逐项核对并落实接受项
verification:
  - "Markdown 相对链接检查：PASS（6 个文件，13 个链接）"
  - "git diff --check：PASS"
  - "python3 scripts/wuyong_skill_versions.py verify：PASS（OK）"
  - "python3 scripts/run_strong_model_wizard_residual_selftest.py：PASS（1783 个可读文件）"
  - "python3 scripts/run_all_checks.py --mode quick --format json --summary-only --progress never：PASS（70/70）"
publish_rule: amend 后的完整修正提交必须在 push 前重新通过独立 commit review
```
