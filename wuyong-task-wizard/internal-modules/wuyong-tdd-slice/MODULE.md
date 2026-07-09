---
name: wuyong-tdd-slice
description: 当用户需要对单个 vertical slice 按 red-green-refactor 推进，先写失败测试或验收断言，再做最小实现、验证、证据记录和 handoff 时使用。
---

# wuyong-tdd-slice

`wuyong-tdd-slice` 固定单个 vertical slice 的 TDD 执行纪律：red -> green -> refactor -> evidence -> handoff。

## 优先入口

- 报告模板：`templates/tdd-slice-report-template.md`
- 纵切片计划来源：`wuyong-vertical-slice-planner`
- 证据分流：`wuyong-evidence-guardian`
- Web 验收策略：`references/web-validation.md`
- 正式 Worker 场景：`wuyong-task-playdown`

## 核心约束

- 只针对一个 vertical slice。
- 先写失败测试或明确验收断言，再写实现。
- 测试必须验证 public behavior，不测私有实现细节。
- 一次只推进一个最小行为。
- 不能一次性写一堆测试再补一堆实现。
- 不能把 API smoke 冒充 UI / E2E 验收。
- Web slice 必须先确认 server lifecycle，再按 reconnaissance-then-action 执行；动态页面在 DOM 检查、截图或交互前必须等待稳定状态，例如 `networkidle` 或明确 selector。
- Web UI 验收应优先验证用户可见 public behavior；截图、DOM dump、console log、trace 等 raw evidence 只能进入 `ARTIFACT_ROOT`。
- 不能把 partial 写成 pass。
- raw evidence 写 `ARTIFACT_ROOT`。
- Markdown context 只写 summary、manifest、artifact links。
- 如果当前任务来自 `wuyong-task-playdown` Worker，必须只执行当前 task，不领取下一个。

## 标准流程

1. 读取 vertical slice scope、acceptance、evidence、rollback。
2. 明确要验证的第一个 public behavior。
3. RED：写一个失败测试或验收断言。
4. GREEN：写最小实现让它通过。
5. REFACTOR：清理接口和命名，不扩大范围。
6. VERIFY：运行测试、记录命令和输出摘要；Web slice 先做 rendered state reconnaissance，再执行交互断言。
7. EVIDENCE：写 evidence manifest 或 artifact links。
8. HANDOFF：输出 pass / partial / blocked / unverified。

## 按需读取

- `references/README.md`：需要解释 TDD slice 边界、证据和 handoff 格式时读取。
- `references/web-validation.md`：需要验证 local web app、SPA、静态 HTML、浏览器交互、截图或 Playwright/agent-browser 验收时读取。
- `templates/tdd-slice-report-template.md`：需要生成 TDD slice report 时使用。

## 交付与验证

最终交付必须包含 RED、GREEN、REFACTOR、验证命令、证据路径、结果状态、blockers 和下一步最小动作。

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-tdd-slice/scripts/self-test.sh
```
