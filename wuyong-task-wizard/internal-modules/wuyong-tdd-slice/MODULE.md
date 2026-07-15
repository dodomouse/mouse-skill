---
name: wuyong-tdd-slice
description: 单 slice TDD 的 Wuyong 治理桥：优先委派 Superpowers test-driven-development，保留 Slice、Test Co-change、waiver、证据和 handoff。
---

# wuyong-tdd-slice

RED/GREEN/REFACTOR 通用方法由 `superpowers:test-driven-development` 提供；`wuyong-external-capability-adapter` 生成 MethodInvocation。本 module 是 provider 缺失时的 legacy fallback。

## Wuyong 保留职责

- 只执行当前 runnable Slice Contract，不自行领取下一任务。
- Test Oracle Contract 在实现前定义 acceptance、edge、negative 和 regression cases。
- Test Co-change Gate 把行为源码映射到 `<IMPLEMENTATION_ROOT>/test` 中的测试或明确 `waived_by_user`；waiver 不能写成 verified。
- allowed files、`no_touch`、change budget、Worker handoff 和 manifest mapping 继续由 Wuyong 控制。
- Web/UI 验收必须验证用户可见行为；DOM、截图、console、trace 等 raw evidence 只写 `ARTIFACT_ROOT`。
- provider 的测试证据必须回到 Wuyong Verification Gate，不能自行判定完成。

## 调用合同

1. adapter 选择 `external_primary` 或 `legacy_fallback`。
2. RED 必须因目标行为缺失而真实失败；GREEN 必须用同一 oracle 通过。
3. fallback 不重复执行已有副作用；任何切换都先核对执行结果与 evidence projection。
4. 输出 source/test mapping、verification command、artifact links、waiver 和 gaps。

## 权限边界

provider 和 legacy fallback 不得扩大路径、依赖、网络、凭据、Git、commit、push 或 publish 授权。

## 按需读取

- `references/web-validation.md`：Web 验收的 Wuyong 边界。
- `templates/tdd-slice-report-template.md`：Test Co-change 与 evidence handoff。

## 验证

```bash
bash wuyong-task-wizard/internal-modules/wuyong-tdd-slice/scripts/self-test.sh
```
