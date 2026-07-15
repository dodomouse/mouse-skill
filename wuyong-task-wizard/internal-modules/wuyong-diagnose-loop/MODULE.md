---
name: wuyong-diagnose-loop
description: 系统诊断的 Wuyong 兼容桥：优先委派 Superpowers systematic-debugging，保留 Runtime Observation、证据分流与失败分类。
---

# wuyong-diagnose-loop

通用 root-cause 方法由 `superpowers:systematic-debugging` 提供，调用决策由 `wuyong-external-capability-adapter` 生成。本 module 保留为 lossless legacy fallback，不再维护第二份诊断教程。

## Wuyong 保留职责

- Runtime Observation Contract 决定可采集的 logs、healthcheck、console、network、process、port 与 redacted readonly DB probe。
- 变更型 instrumentation、写凭据或 mutation 必须重新经过 Policy Decision；只读观察不能暗中升级权限。
- failure classification 固定区分 environment、test-fixture、product-bug、autotest-bug 与 unknown。
- 动态 Web app 必须等待稳定状态再采集 DOM、截图、console 或 network evidence。
- raw evidence 只写 `ARTIFACT_ROOT`；摘要、manifest 和 artifact link 才能进入 context。
- 不能把环境阻塞、partial 或 provider summary 写成 Verification Gate pass。

## 调用合同

1. Wuyong admission 先于 MethodInvocation。
2. adapter 选择 `external_primary` 或 `legacy_fallback`。
3. 有副作用的修复只走一个 maker；宿主交接失败后不得重复已发生的副作用。
4. 输出复现证据、failure class、observations、remaining gaps 和 regression handoff。

## 权限边界

provider 和 legacy fallback 不得扩大 allowed paths、网络、凭据、Git、commit、push 或发布授权；未知副作用必须标记 `unknown_outcome`。

## 按需读取

- `references/web-diagnostics.md`：Web/runtime observation 的 Wuyong 特有边界。
- `templates/diagnosis-report-template.md`：diagnosis/evidence handoff。

## 验证

```bash
bash wuyong-task-wizard/internal-modules/wuyong-diagnose-loop/scripts/self-test.sh
```
