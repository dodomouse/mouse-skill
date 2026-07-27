# wuyong-task-init

## 定位

`wuyong-task-init` 是项目级初始化、刷新和检查模块。它不接管任务生命周期，不替代
Wizard，不替代 `wuyong-code-map`，不替代 `wuyong-business-map`，也不直接修改产品源码。
所有用户请求仍由 `$wuyong-task-wizard <task>` 接收并在内部归一化为：

```yaml
route: project-init
internal_module: wuyong-task-init
task_init_action: initialize | refresh | validate
```

本模块只负责编排项目画像、范围建议、命令目录、验证配置、领域能力请求、受管理的
`AGENTS.md` 区域和新鲜度记录。项目画像以互斥 `role/authoritySource` 引用既有统一术语：
Business Map 文件只作为其投影，用户维护领域文档可作为权威输入；模块不复制 Business
Map 事实，也不创建空 `CONTEXT.md`、术语或 ADR 占位文件。Scope Lock 与
Verification Gate 的完成权限仍属于 Wizard。

## 强模型基线

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
weak_model_compatibility: best-effort
```

## 支持动作

```yaml
initialize:
  - existing-project
  - greenfield-project
refresh:
  - project-profile
  - code-map
  - business-map
  - command-catalog
  - verification-profile
  - freshness-record
validate:
  - structure
  - references
  - freshness
  - scope-policy
  - command-catalog
  - verification-profile
  - agent-instructions
```

## 触发条件

应加载：

- 用户明确要求初始化工程的 Agent 开发体系；
- 用户要求给已有工程补代码地图、背景知识和开发约束；
- 用户要求刷新已有工程基线、工程画像、代码地图或背景知识；
- 用户要求检查项目画像、工程资料或 Agent 开发约束是否过期；
- 用户要求把新项目初始化为适合强 Agent / Codex 长期开发的工程；
- 用户要求建立防止 Agent 扩大修改范围的项目级约束。

不应加载：

- 普通 Bug 修复、功能开发、构建、测试或文档修改；
- 普通只读代码分析；
- 单独生成代码地图或单独维护业务知识库；
- 当前任务只需要 Scope Lock；
- 用户没有要求项目级初始化、刷新或检查。

单独代码地图请求继续交给 `wuyong-code-map`，单独业务知识请求继续交给
`wuyong-business-map`。`project-init` 不是公开菜单项。

## 权限规则

下列授权彼此独立，不得互相推导：

| 授权 | 允许内容 | 不允许推导 |
| --- | --- | --- |
| 读取授权 | 目标项目与显式 allowed paths | 不等于任何写入授权 |
| 项目目录写入授权 | 五个项目级配置 | 不等于产品源码、地图或知识库写入 |
| 代码地图写入授权 | 目标项目的 `.code-map/**` | 不等于产品源码写入 |
| 业务知识写入授权 | 目标项目的授权 knowledge root | 不等于 public publish |
| `AGENTS.md` 修改授权 | 受管理区域的插入或替换 | 不得覆盖用户区域 |
| 仓库外写入授权 | 必须由用户另行明确给出 | `--project-root` 不能扩大到其父目录 |

代码地图和业务知识只能在当前用户请求、目标项目路径及当前 Scope Session 允许范围内写入。
项目级规则只给未来 Scope Lock 提供建议，不能替代未来任务的实时授权。代码地图、业务知识
和项目画像均不能授予当前或未来任务写权限。

## 固定边界

- 不修改 `src/`、`tests/`、构建配置或其他产品文件；
- 不自动安装依赖、`git init`、创建分支、commit、push、PR 或发布；
- 不覆盖既有项目配置或用户编辑过的模块产物；
- `AGENTS.md` 只维护成对标记之间的区域，标记损坏时 fail closed；
- no-touch / unreadable 路径在遍历前剪枝，不读取其内容；
- 命令只接受项目文件、CI、包管理配置或用户输入提供的证据；
- 静态扫描、文件名、目录、import、测试候选和 Agent 解释只能是
  `possible|unverified|review_required`；
- `domainLanguage` 与 `decisionRecords` 只引用已存在的项目证据；缺少来源时保持空引用；
- Decision Record 只有 `durable_impact`、`real_alternatives_and_tradeoffs`、
  `future_rationale_value` 三条件全部成立时才建议建立，并必须包含非空 Context、Decision、
  Consequences；
- stale 地图只提供建议，不能形成阻断级事实；
- 初始化产物不能替代当前任务的 Scope Lock、Test Evidence 或 Verification Gate。

## 最小项目产物

```text
project.agent-profile.json
project.scope-policy.yaml
project.verification-profile.yaml
project.command-catalog.yaml
project.init-manifest.json
```

获得独立授权后，还可编排 `.code-map/**`、`docs/knowledge/**` 和 `AGENTS.md` 受管理区域。
JSON-compatible YAML 是无第三方依赖时的确定性落盘格式，仍是合法 YAML 1.2。
`domainLanguage` 与 `decisionRecords` 是 `project.agent-profile.json#knowledge` 内的可选兼容字段，
不增加第六个基础产物；旧 `schemaVersion: 1.0` 画像缺少这两个字段时仍可读取和校验。

## 执行入口

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-init/scripts/task_init.py plan --project-root /absolute/project --mode existing-project --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-init/scripts/task_init.py initialize --project-root /absolute/project --mode existing-project --write-authorized --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-init/scripts/task_init.py refresh --project-root /absolute/project --target code-map --write-authorized --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-init/scripts/task_init.py validate --project-root /absolute/project --strict --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-init/scripts/task_init.py freshness --project-root /absolute/project --format json
```

所有命令非交互、路径参数化、支持 JSON、具有稳定退出码和 reason code。`plan` 与
`freshness` 只读；`initialize` / `refresh` 的写入必须显式携带相应授权。

## 组合关系

- 代码地图：读取 `../../../wuyong-code-map/references/项目代码地图实例协议.md`，
  调用其 scan-plan 能力并保持 `.code-map/` 目录与可信度规则，不复制第二套图谱格式。
- 业务知识：复用 `wuyong-business-map` 的 source/claim/ontology/graph/gap 治理；
  无来源结论只写 proposal / review_required。
- Scope：由 Wizard `internal-runtime/scope-lock/` 在项目写入前建立真实 Session。
- Verification：由 Wizard Test Evidence / Verification Gate 绑定命令、退出码和实际 Diff。
- 新工程：复用 `prompt-packs/agent-friendly-project.md` 的无覆盖、无 Git/依赖副作用规则，
  但新旧工程生成相同项目级格式。

## 按需读取

- `references/project-init-contract.md`：命令、状态和产物合同；
- `references/existing-project-policy.md` / `greenfield-project-policy.md`：两种项目模式；
- `references/code-map-integration.md` / `business-map-integration.md`：领域能力编排；
- `references/constraint-derivation-rules.md`：项目规则只能作为建议的推导边界；
- `references/agents-md-update-policy.md`：受管理区域合并；
- `references/refresh-and-freshness-policy.md`：新鲜度与刷新状态；
- `templates/*.schema.json`：项目产物机器合同。

## 验证

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-init/selftests/test_task_init.py
bash wuyong-task-wizard/internal-modules/wuyong-task-init/scripts/self-test.sh
python3 scripts/run_project_init_routing_selftest.py
```

只有实际命令全部通过、没有跳过、Scope Audit 与完整仓库验证通过时，仓库任务才能报告
`pass`。计划、文件存在、缓存、静态候选或自报结果都不是完成证据。
