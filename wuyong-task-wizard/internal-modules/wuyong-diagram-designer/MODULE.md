# wuyong-diagram-designer

`wuyong-diagram-designer` 是 `wuyong-task-wizard` 拥有的通用内部模块，用于把自然语言、结构化说明、代码关系、业务流程、状态转换、系统组件或已有图形源文件转换为可编辑、可重复生成、可版本管理、可验证的图形产物。

它不是公开 Skill，不提供独立入口，不增加 task-wizard 菜单项。用户仍只通过 `$wuyong-task-wizard` 的 6 个公开分支进入；只有明确绘图意图命中 diagram secondary route 时才按需加载。

## 核心约束

- 不包含任何产品、项目、行业或协议的业务逻辑。
- 用户业务名词只能作为 `DiagramSpec` 的普通内容进入节点、边、标签或说明。
- 默认以代码方式生成 SVG；复杂图必须先建立 `DiagramSpec`，再渲染。
- `DiagramSpec` 和 SVG 是可编辑 source of truth；Mermaid、DOT 是次级交换格式；PNG 只是发布产物。
- 不使用图片生成模型绘制逻辑严谨的流程图、架构图、状态图或工程信息图。
- 图形修改优先使用基于稳定 ID 的 patch，不重新猜测整张图。
- 缺少关键分支语义时，只询问最小澄清问题。
- 不能根据视觉位置猜测业务含义；YES、NO、成功、失败、条件和状态转换标签必须绑定到具体 edge。
- 未通过图形验证时不得输出 pass；图形渲染成功不代表相关业务功能已经实现。

## 适用范围

- 流程图、决策流程图、系统架构图、软件架构图、模块关系图、组件图、部署图、网络拓扑图、数据流图、状态机图、时序图、泳道图、依赖关系图、决策树、组织结构图、实体关系图、生命周期图、发布流程图、审批流程图、故障诊断流程图。
- 带说明面板和底部结论条的工程信息图。
- 对已有图中的节点、箭头、分支、标签和连线进行基于 ID 的精确修改。

## 不适用范围

- 照片生成、人物画像、艺术插画、宣传海报、产品渲染图。
- 纯 UI mockup。
- 基于数值数据的统计图表。
- 用户只要求解释概念、只询问 Mermaid/SVG/Graphviz 语法，或明确要求不要画图。
- 当前任务没有图形产物。

## 标准流程

1. 判断是否存在明确绘图意图，并确认没有负向绘图意图。
2. 将输入归一化为 `DiagramSpec`；复杂图先建立节点、边、端口、分支和布局模型。
3. 运行 `validate_diagram.py` 校验 schema、节点、边、端口、分支和布局。
4. 使用 `render_diagram.py` 确定性生成 SVG 和可浏览 HTML；按需导出 Mermaid 或 DOT。
5. 修改已有图时读取原 `DiagramSpec`，使用 `patch_diagram.py` 只改目标 ID，再重新验证和渲染。
6. 输出图形 manifest、validation report、patch summary 和已知限制。

## 按需读取

- `references/diagram-spec.md`：需要创建或审查 `DiagramSpec` 字段时读取。
- `references/diagram-types.md`：需要选择图类型或节点/边语义时读取。
- `references/layout-and-routing-rules.md`：需要布局、端口、waypoints 或连线规则时读取。
- `references/editing-protocol.md`：需要修改已有图形时读取。
- `references/verification-checklist.md`：完成前验证或审查图形产物时读取。

## 脚本入口

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/validate_diagram.py --spec input.diagram.json
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/render_diagram.py --spec input.diagram.json --output-dir output --formats svg,html --validate
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/patch_diagram.py --spec input.diagram.json --patch patch.json --output output.diagram.json --validate
```

脚本只使用 Python 标准库，不联网、不安装依赖、不读取凭据、不写未授权路径。

## 交付与验证

最低验证：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/test_diagram_renderer.py
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/test_diagram_validator.py
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/test_diagram_patcher.py
bash wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/self-test.sh
```

完成证据必须包含 `DiagramSpec`、SVG/HTML 或交换格式产物、validation report、必要时的 patch summary。PNG adapter 不可用时不得伪造成功，PNG 状态只能是 blocked 或 unverified。
