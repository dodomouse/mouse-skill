# Mouse Skill

吴勇自管理的 Codex Skill 源码仓库，面向 `GPT-5.6 Sol` 及更强自主工程模型。这里不再用大量 Skill 教模型如何分析、计划、拆分、Review 或总结；只保留模型无法可靠自证的确定性、安全、持久化、宿主适配和项目知识能力。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
weak_model_compatibility: best-effort
```

## 使用入口

普通任务只需：

```text
$wuyong-task-wizard <task>
```

工程项目恢复的唯一别名：

```text
$wuyong-task-resume [<task_id>]
```

用户不需要选择内部 route、profile、facade、Module 或 agent cohort。退役调用名只由 Wizard 的中央兼容表轻量归一化，不安装或加载旧组件。

## 当前能力面

<!-- BEGIN GENERATED: public-capabilities -->
<!-- SOURCE OF TRUTH: wuyong-skill-versions.md + skill.capability.json + internal module registry. DO NOT EDIT. -->

公开可安装 Skill 共 7 个；invocation 三轴由 capability metadata 决定：

| Skill | Invocation | 角色 |
| --- | --- | --- |
| `wuyong-task-wizard` | `USER_ENTRY+MODEL_DISCOVERABLE` | 唯一公开任务入口 |
| `wuyong-task-resume` | `USER_ENTRY` | 唯一公开的工程项目恢复别名 |
| `wuyong-code-map` | `USER_ENTRY+MODEL_DISCOVERABLE` | 系统代码地图能力：建立跨层影响、业务行为、架构依赖和测试候选，并提供有界查询、Honest Zero、增量影响与外部候选摄取 |
| `wuyong-architecture` | `USER_ENTRY+MODEL_DISCOVERABLE` | 统一治理领域、上下文、模块、依赖、架构评审、文档、ADR 和渐进重构的 Architecture Intelligence cluster |
| `wuyong-business-map` | `USER_ENTRY+MODEL_DISCOVERABLE` | 业务地图和业务知识图谱能力：管理业务定义、外部资料采用、前端控件业务语义、手册与测试关系、点击路径、领域模型、知识图谱和验证缺口 |
| `wuyong-business-knowledge` | `USER_ENTRY+MODEL_DISCOVERABLE` | 以现有业务地图为前置，研究外部领域知识，并生成可离线浏览的知识站点与复核材料 |
| `wuyong-workflow-runtime` | `USER_ENTRY+MODEL_DISCOVERABLE` | Deterministic project-local Managed workflow persistence, bounded recovery, path conflict, evidence and resume support. The separate newest-three Wizard Session Store does not trigger admission or become workflow state. |

注册内部 Module 共 8 个，全部为 `INTERNAL_ONLY`：

```text
wuyong-chrome-access
wuyong-diagram-designer
wuyong-policy-enforcer
wuyong-verification-gate
wuyong-task-context
wuyong-task-init
wuyong-artifact-provenance
wuyong-skill-maintenance
```

Architecture、Code Map、Business Map 与 Business Knowledge 保持用户可直接调用；Workflow Runtime 也保留兼容用户入口并允许 Wizard 按需发现。内部 Module 不进入公开 Registry。
<!-- END GENERATED: public-capabilities -->

## 执行成本合同

Context Cost 不用 `startup_required_files` 代替真实成本。运行 `python3 scripts/context_governance.py --format json` 可分别得到每个 Skill 的 catalog-resident、activation、conditional-reference、active-total、比较 token、accepted-baseline delta 与 historical milestone delta；生成 Registry 保存兼容投影。Token estimate 只用于比较，不是真实 tokenizer oracle。

每次 Wizard 激活都会在调用时工作目录下保存一组 bounded context 与中间产物 manifest，并只保留
`codex_context/wizard-sessions`、`codex_artifact/wizard-sessions` 中 marker 完整的最新 3 组。
Direct Execution 仍不创建 task id、Managed snapshot 或 workflow state；写任务记录真实 workspace
baseline（Git worktree 使用 Git evidence，普通目录使用递归 filesystem evidence），最终由 actual
Diff、Scope 与 Verification Gate 判定。Managed Workflow admission 和临时宿主委派的
branch 规则只在 Wizard 指针命中后加载。

需要持久决策轨迹的 admitted Managed Workflow 可按需使用未注册的 `internal-runtime/decision-graph`：
它只保存不可变 Decision、规范引用与因果关系，并生成可重建投影；不加入普通启动上下文，通用
Session Store 也不触发 Decision Graph 或 Managed admission。它不接管 Workflow、Business Map、
Artifact、Policy 或 Verification 的权威数据。

## Windows 与 POSIX 恢复

Task Context 的 POSIX/Windows secure snapshot、resume selection 与 reconciliation 以实现、capability 和平台 selftest 为事实源；缺少安全原语时 fail closed，不维护第二套状态机。需要细节时查询 `wuyong-task-context` 和 `wuyong-task-resume` 的 canonical contracts。

## 安装

仓库根安装器从 `wuyong-skill-versions.md` 读取公开 Registry，安装登记的 7 个 Skill，并随 Wizard 安装经过完整性校验的 Archify 绘图引擎。Archify 位于实际 Skill 根的隐藏目录 `.wuyong-third-party/archify`，不计为新的公开 Skill；安装器同时清理明确 retired 的旧公开 facade：

```powershell
pwsh -File install.ps1
```

```bash
bash install.sh
```

安装器不会创建分支、PR、commit、push 或发布。Codex TUI keymap 默认只检查；修复配置必须由用户另行明确要求。

## 事实源

- 项目执行规则：[`AGENTS.md`](./AGENTS.md)
- 自定义 Skill 规范：[`CUSTOM_SKILL_SPEC.md`](./CUSTOM_SKILL_SPEC.md)
- 公开版本 Registry：[`wuyong-skill-versions.md`](./wuyong-skill-versions.md)
- 内部 Module Registry：[`wuyong-task-wizard/internal-modules/registry.json`](./wuyong-task-wizard/internal-modules/registry.json)
- Wizard 六职责：[`wuyong-task-wizard/SKILL.md`](./wuyong-task-wizard/SKILL.md)
- 架构投影：[`WUYONG_SKILL_CLUSTER.md`](./WUYONG_SKILL_CLUSTER.md)
- 工程地图：[`docs/project-map/README.md`](./docs/project-map/README.md)

字段级合同只在其 canonical owner 维护：Scope、Policy、Verification、Workflow/Context、产物完整性分别归对应 runtime/module；架构文档不复制第二份 schema。

## 验证

Linux、macOS 与普通 POSIX 工作区使用人工维护的正式入口：

```bash
python3 scripts/run_all_checks.py.source --mode full --format json --summary-only
```

Windows SafeNet 工作区使用受保护正式入口：

```powershell
py -3 scripts/run_all_checks_protected.py --mode quick --format json --summary-only
```

其余确定性校验命令：

```bash
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities_source_adapter.py.source
python3 scripts/build_internal_module_registry.py --check
python3 scripts/build_skill_capability_registry_source_adapter.py.source --check
```

`scripts/run_all_checks.py` 仅是内部 SafeNet 受保护执行镜像，不是独立的用户正式入口。

计划、worker 输出、cache 或 checklist 不是 PASS 证据。`partial|blocked|unverified|waived_by_user` 不得写成 `pass`。
