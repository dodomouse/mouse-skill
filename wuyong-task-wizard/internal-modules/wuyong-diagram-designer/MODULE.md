# wuyong-diagram-designer

`wuyong-diagram-designer` 是 `wuyong-task-wizard` 的通用内部绘图模块。它把自然语言、结构化说明、代码关系、业务流程或已有图形描述整理为可编辑、可重复生成、可版本管理和可验证的图形产物。

它不是公开 Skill，也不提供第二个用户入口。只有明确的绘图、图形验证或精确编辑意图才按需加载本模块。

## 完整 Diagram Design 代码与设计操作

固定 Diagram Design 的 291 份完整源资源已合入 `scripts/vendor/diagram-design/`，
`design_operations.py` 默认校验并执行包内代码，不依赖外部 Skill 被发现或安装。
按 [接入合同](references/diagram-design-integration.md) 使用 45 类设计操作合同、完整模板与源指令；
已有受支持类型选择 Archify，其余类型在生成前选择原生 HTML 后端，实际由当前宿主模型完成设计，
再运行源 self-check 和 SVG／PNG 导出。准备合同不等于已生成，后端失败后不静默切换。

## 核心约束

- 新图的默认绘制与交付由固定版本的 Archify 伴随组件（companion，即随 Wizard 安装的第三方引擎）完成；Archify 的类型化中间表示（Typed IR，即引擎接受的 JSON 图形格式）是对应的可编辑输入。
- DiagramSpec（仓库原有的可版本化图形 JSON 描述）保留为内部建模、验证和稳定 ID（不会随重绘变化的对象标识）编辑能力，不是默认渲染后端。
- 复杂图先建立节点、边、端口、分支和布局，再运行引擎验证与交付。
- PNG、截图和浏览器预览只是发布或检查产物，不能替代可编辑输入。
- 不使用图片生成模型绘制逻辑严谨的流程图、架构图、状态图或工程信息图。
- 修改已有图时优先依据稳定 ID 定位对象，不根据屏幕位置猜测业务语义。
- YES、NO、成功、失败、条件和状态转换标签必须绑定到具体边。
- 图形渲染成功只证明产物已生成，不证明图中的业务或代码事实正确。

## 适用范围

- 45 类源设计合同与模板；已映射类型由真实 Archify guide/validate/deliver 完成，原生 HTML 类型由宿主实际编写并检查。
- 上游六个实际程序：Draw.io／Mermaid／Excalidraw 抽取，便携 SVG／PNG 导出和 HTML/SVG self-check。
- 对已有图中的节点、箭头、分支、标签和连线进行基于 ID 的精确修改。
- 验证 DiagramSpec、确定性 SVG 及其布局和连线约束。

## 不适用范围

- 照片、人物画像、艺术插画、宣传海报或产品渲染图。
- 只有文字建议而不需要图形产物的任务。
- 用户只要求解释概念、询问语法，或明确要求不要生成图形。

## 默认 Archify 流程

1. 确认存在明确绘图意图，且没有“只要文字”“不要画图”等否定要求。
2. 选择 Archify 支持且不会损失关键语义的图类型；不支持的类型必须明确说明，不能静默换用旧渲染器。
3. 依据用户输入与可信工程资料建立 Archify Typed IR；缺少关键分支语义时只询问必要信息。
4. 通过 `run_bundled_archify.py` 先运行 `validate --json`，再运行 `deliver --json`。
5. 用户要求或验收条件需要时，对最终 HTML 运行 `visual-check --json`；交付前仍要查看最终载体的实际渲染。
6. 交付可编辑输入、最终产物、命令结果和已知限制。

## DiagramSpec 辅助能力

对既有 DiagramSpec，可使用 `validate_diagram.py` 检查结构与布局，使用 `patch_diagram.py` 依据稳定 ID 修改目标对象。`render_diagram.py` 只保留为既有 DiagramSpec 的兼容入口，不是新图默认后端，也不能在 Archify 验证、交付或视觉检查失败后自动接管并掩盖失败。

DiagramSpec 与 Archify Typed IR 是两套不同格式。本模块不会把 DiagramSpec 直接交给 Archify，也不会在没有明确映射规则时静默转换。需要从旧 DiagramSpec 迁移时，应先确认目标 Archify 类型能保留原图语义，再建立新的 Typed IR 并单独验证。

## 固定 Archify 伴随组件

[tt-a1i/archify](https://github.com/tt-a1i/archify) 是一个独立的第三方绘图引擎（Apache-2.0；过渡前的贡献保留 MIT 授权）。仓库保存其固定版本快照用于审计和兼容回归；标准安装由 Provider Manager 按激活锁安装同一固定提交。

`run_bundled_archify.py` 是新图默认绘制与交付入口。它通过 Provider Hub 解析受管理 Archify 和旧安装位置，再通过 Node.js 调用公开命令行入口；不搜索全局 `PATH`。`bundled_archify_entrypoint.py` 仅保留为旧快照兼容校验库，末尾的历史 `main` 不得直接调用，也不登记为执行入口。

这条链路不导入或修改 Archify 内部代码，也不会在运行时下载、更新或安装依赖。默认只使用 Provider Hub 返回的受管理绝对路径；旧 `.wuyong-third-party/archify` 由同一解析器完成兼容校验。显式 `--archify-bin`、`--archify-root` 或对应环境变量仅在受管理候选完全不存在时作为开发覆盖，不会读取仓库快照，也不会自动搜索 `PATH`。发现半安装或无效候选时直接报告不可用，不能由开发覆盖掩盖。

Archify 入口代理当前上游帮助中列出的全部公开顶层命令。它只提供引擎命令执行能力，不负责路径授权、任务状态判断或事实核验。调用前仍须确认输入和输出路径属于当前任务范围；`brands capture` 等联网操作、`preview` 或 `--open` 等浏览器操作、`demo` 等批量写入必须先由 Wizard 按真实动作完成风险分类与授权判断。命令退出码与回执只作为本次验证材料。

## 按需读取

- `references/diagram-design-integration.md`：使用默认安装的 Diagram Design 外部设计资源时读取。
- `references/archify-integration.md`：默认绘制、交付、比较或视觉检查时读取。
- `references/diagram-spec.md`：处理既有 DiagramSpec 或进行内部建模时读取。
- `references/diagram-types.md`：选择图类型或节点、边语义时读取。
- `references/layout-and-routing-rules.md`：处理布局、端口、途经点或连线时读取。
- `references/editing-protocol.md`：修改已有 DiagramSpec 时读取。
- `references/verification-checklist.md`：交付前验证图形产物时读取。

## 脚本入口

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/run_bundled_archify.py validate architecture input.json --json
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/run_bundled_archify.py deliver architecture input.json output.html --json
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/validate_diagram.py --spec input.diagram.json
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/patch_diagram.py --spec input.diagram.json --patch patch.json --output output.diagram.json --validate
```

DiagramSpec 辅助入口只使用 Python 标准库，不联网、不安装依赖。默认 Archify 入口要求宿主已安装 Node.js 18 或更高版本；没有显式位置覆盖时，只使用经过完整校验的固定快照。

## 最低验证

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/test_diagram_renderer.py
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/design_operations_selftest.py
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/test_diagram_validator.py
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/test_diagram_patcher.py
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/test_archify_provider_hub_contract.py
bash wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/self-test.sh
```

Archify 是新图默认引擎，因此交付至少需要真实的 `validate` 与 `deliver` 成功结果；需要视觉检查时还必须实际运行 `visual-check`。这些结果也不能自动把整个工程任务标记为通过。
