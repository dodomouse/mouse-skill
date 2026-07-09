---
name: wuyong-testcase-normalizer
description: 当用户需要把 bug 报告、复现步骤、日志、截图、接口样例或验收说明整理成可运行或可追踪的标准测试用例时使用。
---

# wuyong-testcase-normalizer

`wuyong-testcase-normalizer` 把零散验证材料变成稳定 test case。

## 优先入口

- Autotest playbook：`playbooks/autotest-mvp.md`
- Evidence manifest 模板：`templates/evidence-manifest/template.md`

## 核心约束

- 不把无法复现的行为标为 pass。
- 缺少 runner、fixture、command 或 expected output 时标记 blocked 或 unverified。
- normalized testcase 必须包含输入、步骤、期望、实际、证据、traceability 和状态。
- 缺口必须进入 gap report，无法澄清时标记 needs_clarification。
- executable 用例必须给出 runner、fixture、command 和 expected output。
- 原始证据只链接，不复制进 Markdown-only context。

## 标准流程

1. 提取场景、前置条件、输入、步骤、期望结果和实际结果。
2. 标准化 fixture、命令、断言和环境要求。
3. 合并重复用例，拆分混合用例。
4. 标记 executable、需人工验证、阻塞和未验证项。
5. 输出最小可运行测试、gap report 或测试设计。

## 交付与验证

交付应包含标准测试表、runner 状态、fixture 状态、证据 manifest 和剩余缺口。
