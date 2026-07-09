---
name: wuyong-hmex-intake
description: 当用户需要把松散任务整理为 HMEX 输入卡，明确 Human 目标、Machine 上下文、Evidence 要求和 eXception 风险，再生成可执行 work order 时使用。
---

# wuyong-hmex-intake

`wuyong-hmex-intake` 把模糊请求转换成可执行输入卡。

HMEX 在本仓库中是本地 intake 结构：

- Human：目标、约束、决策、权限和验收。
- Machine：仓库状态、工具、环境、数据和执行限制。
- Evidence：验证命令、证据路径、manifest 和通过标准。
- eXceptions：阻塞、风险、缺失输入和未验证假设。

输出 work order 时必须包含 exit contract：完成条件、停止条件、blocked 条件和验收证据。

## 优先入口

- 模板：`templates/work-order/template.md`
- 集群说明：`WUYONG_SKILL_CLUSTER.md`
- upstream 状态：`upstream-audits/hmex.md`

## 核心约束

- 不声称兼容未验证的外部 HMEX 标准。
- 缺少关键信息时标记 blocked 或 unverified，不补造输入。
- 原始证据写入 artifact/evidence 目录，Markdown 只保留摘要和链接。

## 标准流程

1. 提取 Human 目标、边界、禁止事项和验收。
2. 提取 Machine 上下文：仓库、文件、工具、权限和日期。
3. 提取 Evidence 要求：命令、产物、manifest、判定信号。
4. 提取 eXceptions：风险、阻塞、未验证内容和待决策点。
5. 生成 work order 或把缺口列为 decision request。
6. 明确 exit contract，避免任务无限扩张或把 blocked 当成 pass。

## 交付与验证

交付必须包含 HMEX 四栏、执行边界、证据要求和当前状态：`pass | partial | blocked | unverified`。
