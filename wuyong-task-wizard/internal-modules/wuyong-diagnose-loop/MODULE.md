---
name: wuyong-diagnose-loop
description: 当用户需要对失败进行诊断循环，按 reproduce、minimize、hypothesize、instrument、fix、regress 推进，并区分环境、夹具、产品、自动化测试和未知原因时使用。
---

# wuyong-diagnose-loop

`wuyong-diagnose-loop` 固定失败诊断循环：reproduce -> minimize -> hypothesize -> instrument -> fix -> regress。

## 优先入口

- 诊断报告模板：`templates/diagnosis-report-template.md`
- 测试用例整理：`wuyong-testcase-normalizer`
- 证据审计：`wuyong-evidence-guardian`
- Web 诊断策略：`references/web-diagnostics.md`
- 单 slice 修复：`wuyong-tdd-slice`

## 核心约束

- 先复现，再修复。
- 不复现不修复。
- 不靠猜测改代码。
- 每个假设必须绑定观测或证据。
- 插桩必须可回收，不得留下无关调试输出。
- 修复后必须跑回归验证。
- 失败原因必须区分 environment、test-fixture、product-bug、autotest-bug、unknown。
- Web 失败必须区分 server lifecycle、selector/timing、browser state/auth、network/API、product UI behavior 和 automation harness 问题。
- 动态 Web app 的 DOM、截图、console 或 network 观测必须在等待稳定状态后采集；不得把 timing race 误判为产品 bug。
- 运行态观察必须通过 Runtime Observation Contract：只读采集 tail_logs、test_logs、dev_server_healthcheck、browser_console、network_trace、process_status、port_check 或 redacted readonly_db_probe；write credentials 或 mutation 默认 blocked。
- 不能把环境阻塞写成代码修复成功。
- 不能把 partial 写成 pass。
- raw evidence 写 `ARTIFACT_ROOT`。

## 标准流程

1. 复现失败。
2. 最小化失败输入。
3. 分类失败类型。
4. 提出最多 3 个假设。
5. 给每个假设设计观测。
6. 先运行 Runtime Observation Contract，再插桩或采集证据；raw logs、截图、trace 和 network payload 进入 ARTIFACT_ROOT。
7. 修复最小原因。
8. 运行回归。
9. 写 diagnosis report。
10. 交给 `wuyong-evidence-guardian` 审计。

## 按需读取

- `references/README.md`：需要选择 failure classification、hypothesis 和 regression 边界时读取。
- `references/web-diagnostics.md`：失败涉及 local web app、SPA、浏览器自动化、selector、console、network、HAR、截图、登录态或 E2E timing 时读取。
- `templates/diagnosis-report-template.md`：需要生成 diagnosis report 时使用。

## 交付与验证

最终交付必须包含复现命令、最小失败、分类、假设、观测、修复、回归、证据和剩余风险。

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-diagnose-loop/scripts/self-test.sh
```
