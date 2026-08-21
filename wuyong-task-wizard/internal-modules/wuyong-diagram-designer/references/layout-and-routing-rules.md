# Layout And Routing Rules

布局模式：

- `auto-layered`：按 `rank`、`lane`、`order` 自动分层，适合流程图、依赖图和架构图。
- `manual`：保留固定坐标、端口和 waypoints，适合复杂工程图和精确修改。
- `swimlane`：支持水平或垂直泳道、lane title、lane boundary 和跨泳道 edge。
- `grid`：适合组件图、网络拓扑和部署图。

连线规则：

- 默认 orthogonal routing。
- edge 连接节点边界端口，不连接节点中心。
- 支持 marker arrowhead、source port、target port、折线路径、waypoints、圆角折线、edge label、branch role 样式、dashed/solid/double、双向和无箭头边。
- edge label 必须基于 edge ID 生成 DOM id。
- 不得通过图像视觉位置推断边语义。

字体只声明 fallback：

```text
"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Source Han Sans SC", sans-serif
```

不得下载、复制或提交字体文件。
