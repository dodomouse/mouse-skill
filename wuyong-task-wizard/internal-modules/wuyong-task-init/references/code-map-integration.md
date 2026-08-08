# Code Map Integration

本模块只编排 `wuyong-code-map`，权威协议是：

```text
wuyong-code-map/references/项目代码地图实例协议.md
```

流程：

1. 解析当前任务项目根与 allowed filters / excluded / no-touch / unreadable 边界；
2. 生成 current-task scan-plan 请求；legacy authorization 字段固定为兼容 no-op；
3. 调用现有 `project_scan_plan.py` 的 `build_plan()`，且不提供 `out_dir`，不复制扫描规则也不启动第二个 writer；
4. 调用 `build_canonical_artifact_bundle()` 得到内存 bytes，把扫描计划、`code-map.json`、graph、index、report 和 manifest 合并进 Task Init 的唯一原子 transaction；
5. 把索引、revision、状态和缺口写回 project manifest/profile；
6. canonical bundle 结构完整时初始化状态为 `ready`，其中静态事实仍保持 `possible|unverified|review_required`；既有 graph 损坏、partial 或 stale 时保持 `blocked|partial|proposal`，不得覆盖冒充修复。

文件名、目录、import、调用关系、静态扫描、测试候选和 Agent 解释只能是
`possible|unverified|review_required`。stale 图谱只提供建议；代码地图永远不授予写权限。
