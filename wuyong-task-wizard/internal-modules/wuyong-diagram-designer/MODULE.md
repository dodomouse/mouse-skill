# wuyong-diagram-designer

`wuyong-diagram-designer` 是 `wuyong-task-wizard` 的内部 Diagram Capability / Facade / Adapter。它只在 diagram intent 命中后按需加载，负责把 mouse-skill 的任务上下文归一化为稳定请求、选择后端、调用独立 Diagram Engine，并把 engine receipt 归一化为可进入 artifact provenance 与 Verification Gate 的证据。

它不是公开 Skill，不新增 Wizard 菜单或第二入口。普通非绘图任务不得加载本模块的 Archify 集成文档、探测 Archify、读取外部 schema 或执行 `doctor`。

公共激活链的所有者是 `wuyong-task-wizard`：公开 `SKILL.md` 仅声明紧凑的按需规则；明确 diagram intent 命中后，Agent/Skill 才读取小型 activation reference、依据用户请求与可信工程资料构造 Typed IR/DiagramRequest，再调用 `scripts/diagram_activation_bridge.py`。Bridge 只接收结构化请求，使用确定性 route result 的 `optional_modules` 解析 internal module registry，并从 registry 的 `activation` 合同调用本 facade；它不读取 Markdown 或从自然语言生成 IR。用户无需知道或手工选择本内部 Module。否定绘图和普通任务在 route 阶段结束，保持零 module、零 temp、零 facade、零 Archify probe、零 artifact。

## 所有权边界

独立项目 [tt-a1i/archify](https://github.com/tt-a1i/archify) 是默认 Diagram Engine（MIT License），独立拥有并演进：

- Typed Diagram IR 与 schema；
- diagram-specific validation、layout、routing、port 与 label placement；
- composition checks、SVG/HTML viewer rendering、visual quality 与 `visual-check`；
- diagram export、architecture delta 和 diagram-specific structured diagnostics。

本模块只拥有：

- diagram intent/type routing 与 mouse-skill task-context integration；
- `DiagramRequest` / `DiagramResult`、输入归一化和后端选择；
- Archify availability、version/capability 检测及公开 CLI invocation；
- receipt normalization、policy/artifact/verification integration；
- deterministic fallback、旧 `DiagramSpec` compatibility 与 stable-ID semantic patch orchestration。

本模块不得复制、vendor、fork 或 import Archify 的 schema、renderer、layout、routing、viewer 或 validator，不读取其内部实现，也不得自行修补 SVG、重新布局或绕过 engine validation。Archify Typed IR 对 adapter 是 opaque source：可以把路径交给公开 CLI；需要 semantic patch 时，只能依据公开 IR contract 修改明确 stable ID，随后重新调用 Archify validation/delivery。

## 稳定边界

mouse-skill 的领域边界为：

```text
MouseSkill DiagramRequest v1
          |
          v
   Archify CLI Adapter
          |
          v
  Archify Typed IR + Receipt
          |
          v
MouseSkill DiagramResult v1
```

- `templates/diagram-request.schema.json` 定义请求；它不复制或嵌入 Archify IR schema。
- `templates/diagram-result.schema.json` 定义归一化结果；`engine_evidence` 与 `task_verification` 必须分层。
- `templates/stable-id-patch.schema.json` 定义最小 stable-ID patch envelope；patch 后必须由 Archify validate/deliver。
- 旧 `DiagramSpec 1.0` 只保留为显式 compatibility input，不再是 canonical Diagram IR，也不允许静默转换。

## 默认执行流

1. Wizard 公共入口命中 diagram secondary route，且 route result 的 `optional_modules` 恰好选择本模块后，activation bridge 才从 registry 解析 facade；普通 route 在此之前返回。
2. 校验 `DiagramRequest v1`，完成 type mapping、semantic-loss 与 required-capability 判断。
3. 按配置发现 Archify：显式 executable、`ARCHIFY_BIN`、configured install、`PATH`；`ARCHIFY_ROOT` 仅用于定位独立安装，正式实现不得硬编码本机路径。
4. fail-closed 地确认 availability、受支持版本和命令/type capability。
5. 原生 Archify IR 作为 opaque file 交给公开 CLI。delivery 的标准事务是 `validate --json` → `deliver --json` → 按 request 执行 public `export --svg/--png --json` → 按 policy 执行 `visual-check --json`；未请求 export 时不创建独立 SVG/PNG。
6. `visual-check` required 时，artifact 目录必须与 source/baseline/patch/patched-source 及 CLI request/result 目录隔离；engine sidecar 不得覆盖输入或 facade evidence。
7. 通过统一的有界 runner 分别增量捕获 stdout/stderr；超限或 timeout 立即终止 task-owned process tree。记录 argv、exit code、observed bytes/SHA、有限 stderr 摘要、终止原因与 JSON receipt，归一化为 `DiagramResult.engine_evidence`；非零退出、无效 receipt、缺失 capability 均不得伪造 PASS。
8. 将 artifact digest、receipt 与 diagnostics 交给 artifact/provenance 和 Verification Gate。adapter 永远只输出 `task_verification.status=not_evaluated`。

Archify PASS 只证明 diagram artifact 通过 engine 检查，不证明图中业务或代码事实正确，也不自动升级为 mouse-skill task PASS。

## Deterministic fallback

legacy renderer 仅是 compatibility fallback，不是第二个主引擎。只有以下前置条件之一成立时才可考虑 fallback：

- Archify 不支持该 diagram type 或显式拒绝有损映射；
- Archify executable 不可用；
- Archify version 或所需 capability 不满足。

还必须同时满足 request 允许 fallback、legacy backend 真实支持全部 required capabilities。Archify 已开始执行后发生 invalid receipt、timeout/crash、validation、delivery 或 visual-check failure 时不得切换 legacy 来掩盖失败。完整决策见 `references/fallback-policy.md`。

quality 不做隐式降级：Archify 只接受 `standard|showcase`；legacy compatibility 只接受调用方显式请求的 `legacy_basic`。任一 profile 不匹配时 fallback 为 `ineligible`。

## Stable-ID patch

patch 是 adapter orchestration，不是 renderer 能力：读取用户指定 source，按 `target_id` 精确匹配一个公开语义对象，写入新的 source，再交给 Archify validate/deliver。禁止基于屏幕坐标猜语义、禁止 in-place 默认覆盖、禁止修改 ID、禁止对零个或多个匹配继续执行。旧 patch 操作只在 `legacy_diagram_spec_1_0` compatibility 路径中保留。

## Direct 与 Managed evidence

- Direct Execution 不创建 `codex_context`、`codex_artifact` 或 runtime ledger；engine receipt 和 artifact digest 作为本次 Verification Gate 的 command/artifact evidence。
- Managed Workflow 由 Wizard/Workflow Runtime 持久化 evidence link、artifact provenance 与 task lifecycle。本模块只返回结构化结果，不拥有 task state。
- 两种模式都必须保持 engine evidence 与 task verification 分离；计划、manifest 或模型声明不是完成证据。

## 按需读取

- `references/diagram-capability.md`：request/result contract 与分层证据。
- `references/archify-integration.md`：公开 CLI、发现顺序、receipt 与已知 contract gap。
- `references/fallback-policy.md`：deterministic routing/fallback。
- `references/diagram-types.md`：mouse kind 到 Archify type 的映射。
- `references/diagram-spec.md`：旧 `DiagramSpec 1.0` compatibility 与迁移。
- `references/editing-protocol.md`：stable-ID semantic patch。
- `references/layout-and-routing-rules.md`：engine ownership 与 legacy 限制。
- `references/verification-checklist.md`：engine/task 两层验证。

## 实现入口

```text
wuyong-task-wizard/scripts/diagram_activation_bridge.py
scripts/diagram_capability.py
adapters/archify_adapter.py
```

既有 `scripts/validate_diagram.py`、`scripts/render_diagram.py` 与 `scripts/patch_diagram.py` 只保留为 `legacy_diagram_spec_1_0` compatibility/fallback 入口；新请求不得把它们当作默认 engine，也不得继续扩展其 layout/renderer/validator 职责。

adapter 只通过 Archify 公开 CLI 集成，不自动安装依赖、不联网、不读取凭据、不写未授权路径。在 Windows 与 POSIX 上都应以 argv list 启动进程，避免 shell quoting；临时目录和输出目录由调用方显式配置。

Wave D2 的外部引擎验收已真实覆盖 `architecture|workflow|sequence|dataflow|lifecycle` 五类 deliver + visual-check、architecture compare，以及 stable-ID patch 后的 validate/deliver/visual-check。Wave D3 把固定中型输入、public SVG/PNG export、运行时 Schema 和真实 Agent forward smoke 作为独立验收层；常规 fake/hermetic selftest 仍不能替代 opt-in 外部引擎或登录 Agent 运行。自动 objective/containment/model 检查不拥有人类或 task completion authority，`visualReview` 必须保持 `pending`，除非另有明确真实审查权威。
