# Layout And Routing Ownership

layout、relationship routing、port placement、label placement、composition checks、SVG/HTML rendering 与 visual containment 全部由独立 Archify Engine 拥有。本模块不定义第二套 geometry contract，不解析 renderer internals，不后处理 SVG，也不根据视觉坐标修复语义。

## Archify primary path

- mouse-skill request 只表达 diagram intent、source reference、quality 与 required capabilities。
- Archify Typed Source 中的 layout/routing 字段以对应 Archify 公开 schema 为准；mouse-skill 不复制其字段定义。
- 对 source 的合法性、节点/label containment、关系线路和 composition quality 的结论必须来自 Archify receipt/visual-check。
- 需要调整布局时修改 Typed Source 的公开语义约束或输入内容，再重新 validate/deliver；不得编辑生成 SVG。
- 字体、viewer、DOM、marker、geometry、routing algorithm 与 Chrome capture 都是 engine implementation detail。

## Legacy compatibility only

旧 renderer 支持的 `auto-layered`、`manual`、`swimlane`、`grid`、ports、waypoints 与 orthogonal routing 只用于既有 `DiagramSpec 1.0` fallback。它们：

- 不是 mouse-skill 0.2 canonical contract；
- 不得映射为或约束 Archify layout implementation；
- 不得新增功能与 Archify 竞争；
- 不能提供 Archify `visual-check`、composition 或 export evidence；
- 只有 fallback policy 允许且 request 不要求上述能力时才能被调用。

旧 diagram 的 edge label/branch role 仍必须绑定 stable edge ID，不能把 YES/NO 当自由文本；这是 compatibility semantic invariant，不是 mouse-skill 对 Archify geometry 的实现要求。

## 失败处理

出现 overlap、crossing、overflow、routing、label 或 containment diagnostics 时，adapter 原样保留 engine evidence并返回相应 failure。不得自行移动节点、删减 label、降低 quality profile、跳过 required visual-check 或切换 legacy 来取得 PASS。
