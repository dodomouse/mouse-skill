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

<!-- GENERATED PROJECTION: wuyong-skill-versions.md + wuyong-task-wizard/internal-modules/registry.json. -->

公开可发现 Skill 共 6 个：

| Skill | 角色 |
| --- | --- |
| `wuyong-task-wizard` | 唯一公开任务生命周期入口 |
| `wuyong-task-resume` | 只读 canonical snapshot 恢复别名 |
| `wuyong-code-map` | 可复算代码图谱、影响和测试候选 |
| `wuyong-business-map` | source/claim/ontology/业务图谱治理 |
| `wuyong-business-knowledge` | 基于 Business Map 的外部领域研究、Review Pack 与离线 HTML Knowledge Site |
| `wuyong-workflow-runtime` | 按需 Managed Workflow、CAS、恢复和 reconciliation |

Code Map、Business Map、Business Knowledge 和 Workflow Runtime 保留 discoverable，是为了 Codex 在未加载 Wizard 上下文时仍能可靠发现其确定性领域能力；文档和普通用户路径仍是 Wizard-first，它们不会随普通任务启动加载。三类地图/知识职责严格分开：Code Map 是实现事实，Business Map 是项目业务事实，Business Knowledge 是外部领域事实；Business Knowledge 强依赖已有 Business Map，并保持其只读。

最简单的业务背景知识研究方式：

```text
cd <project>
$wuyong-business-knowledge
```

若 `<project>/.business-map` 有效会自动使用，并默认生成 `./business-knowledge/`；也可显式指定：

```text
$wuyong-business-knowledge \
  --business-map-root ./custom-business-map \
  --output-root ./docs/business-knowledge
```

注册内部 Module 共 8 个：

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

Scope drift detector、test-evidence、verification、Runtime Foundation 和 Execution Adapter 是普通内部 package/runtime，不为目录整齐注册成 Module。普通工程澄清由当前对话直接承载，不建立持久 Decision Session 或 receipt runtime。

## 执行成本合同

普通 Direct Execution：

```yaml
startup_required_files: 1
startup_references_loaded: 0
runtime_modules_loaded: 0
runtime_artifacts_created: 0
task_context_loaded: false
workflow_loaded: false
task_id_created: false
context_persistence: false
```

写任务仍必须从真实 Git 工作区记录 Scope baseline，并在最终以实际 Diff 检查仓库边界、`no_touch` 和无关修改；它不是逐文件写入审批器。完成仍由真实 Verification Gate 决定，但标准命令的 exit-code oracle、足够的截断摘要以及执行中可解释的生成变化可以形成 PASS，不依赖 opaque Host receipt。

Direct Execution 可以使用宿主原生 temporary subagents 加速可安全重叠的调查、实现和验证；这不会加载 Workflow Runtime，也不会创建 task id、`codex_context` 或 `codex_artifact`。普通非 trivial 工程任务默认采用 `adaptive-safe-overlap`：Scope Kernel 后由强模型原生判断当前 `ready_now`，两个以上方向可安全同时开始且宿主提供 delegation primitive 时优先委派。关键词只作正向提示，不是并行资格门禁；明显单行 typo、简单文档/配置值替换等高置信 trivial 任务保持单 Agent。并行偏好与宿主 `available|unavailable|unknown` 能力分开表达；Route 会自动读取已安装的 native Host 只读 capability probe，缺失时保持 unknown，且 probe 代码存在不等于当前 Host binding 已验证。共享写路径、真实依赖边和冲突外部资源继续串行。

只有显式 workflow、bounded recovery、持久化、跨会话恢复，或需要长期正式 ownership、复杂 recovery、多个持续写入 work units 的协调才请求 Managed Workflow admission。只有 admission 后才允许创建 project-local `codex_context` / `codex_artifact` 和加载 Task Context。

## Windows 与 POSIX 恢复

Task Context 的 secure snapshot 支持：

- macOS/Linux：POSIX `dir_fd`、`O_NOFOLLOW`、directory lock 和 anchored replace；
- Windows：verified-parent handles、reparse-point rejection、named mutex 和 handle-based atomic replace。

只有缺少对应平台安全原语时才 fail closed。Resume 不维护第二套状态机，也不回退到全局 context 或原生 Codex transcript。
省略 task id 时按 active lease、workflow/run identity、branch/worktree 与 latest valid incomplete
自动选取唯一最佳候选；正常 HEAD、branch 或 Dirty drift 自动 reconciliation，并只重跑受影响验证。
Managed Workflow admission 后的 project-local snapshot/context/artifact 写入不需要逐次确认。

## 安装

仓库根安装器从 `wuyong-skill-versions.md` 读取公开 Registry，只安装登记的 6 个 Skill，并清理明确 retired 的旧公开 facade：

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

字段级合同只在其 canonical owner 维护：Scope、Policy、Verification、Workflow/Context、Artifact Provenance 分别归对应 runtime/module；架构文档不复制第二份 schema。

## 验证

Windows SafeNet 工作区优先：

```powershell
py -3 scripts/run_all_checks_protected.py --mode quick --format json --summary-only
```

跨平台 canonical 入口：

```bash
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_internal_module_registry.py --check
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_all_checks.py --mode full --format json --summary-only
```

计划、worker 输出、cache 或 checklist 不是 PASS 证据。`partial|blocked|unverified|waived_by_user` 不得写成 `pass`。
