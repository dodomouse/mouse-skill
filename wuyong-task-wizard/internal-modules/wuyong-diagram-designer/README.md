# wuyong-diagram-designer

由 `wuyong-task-wizard` 按绘图意图加载的通用内部图形生成与编辑模块，不是公开 Skill。

新图默认由固定版本的 [Archify](https://github.com/tt-a1i/archify) Provider（外部能力提供方，MIT License）绘制和交付。`run_bundled_archify.py` 通过 Provider Hub（内部运行库）解析安装回执与受管理入口，再调用公开 Node.js 命令行入口；它不搜索全局 `PATH`。

Archify 默认能力包括：

- architecture、workflow、sequence、dataflow 和 lifecycle 五类图；
- 输入验证、HTML 交付、架构比较和自动视觉检查；
- 受管理安装、固定版本与运行回执的一致性校验。

仓库原有 `DiagramSpec`（可版本化的图形 JSON 描述）保留为辅助能力：

- 验证 DiagramSpec、节点、连线、分支和布局；
- 依据稳定 ID（不会随重绘变化的对象标识）精确修改既有图形。

旧 `render_diagram.py` 仅用于既有 DiagramSpec 的明确兼容需求，不是新图默认后端，也不能在 Archify 失败后自动降级。DiagramSpec 与 Archify Typed IR（类型化中间表示，即引擎接受的 JSON 图形格式）是不同格式，模块不会隐式转换。旧 `.wuyong-third-party/archify` 位置保留一个兼容周期，但仍必须经过 Provider Hub 的身份核对。

本模块不绑定具体业务名称。业务词只来自用户输入、可信工程资料或已有图形描述。

## 默认外部设计资源

Diagram Design 2.6.141 随默认安装部署为独立受管资源，为绘图提供按需设计参考。
来源与校验、安装目录及 Archify 分工见 [接入合同](references/diagram-design-integration.md)。
