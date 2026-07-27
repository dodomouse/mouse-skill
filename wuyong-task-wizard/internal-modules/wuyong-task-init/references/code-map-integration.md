# Code Map Integration

本模块只编排 `wuyong-code-map`，权威协议是：

```text
wuyong-code-map/references/项目代码地图实例协议.md
```

流程：

1. 解析项目根、授权仓库、allowed / excluded / no-touch / unreadable；
2. 生成 `read_only_authorized|write_authorized` scan-plan 请求；
3. 调用现有 `project_scan_plan.py`，不复制扫描规则；
4. 获独立 code-map 写授权时，仅把现有协议产物写到 `.code-map/`；
5. 把索引、revision、状态和缺口写回 project manifest/profile；
6. graph 缺失、partial 或 stale 时保持 `partial|proposal`。

文件名、目录、import、调用关系、静态扫描、测试候选和 Agent 解释只能是
`possible|unverified|review_required`。stale 图谱只提供建议；代码地图永远不授予写权限。
