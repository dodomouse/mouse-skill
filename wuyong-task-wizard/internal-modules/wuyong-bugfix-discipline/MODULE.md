---
name: wuyong-bugfix-discipline
description: Codex native bugfix 纪律：稳定复现、证据化根因、最小安全修复、回归测试和影响检查。
---

# wuyong-bugfix-discipline

本 module 是可独立执行的 native bugfix 规则。默认不调用外部 provider。

## 默认流程

1. 稳定复现目标缺陷，记录最小复现条件和失败信号。
2. 收集足以定位根因的证据，区分环境、fixture、产品代码和测试问题。
3. 定位根因后选择最小安全修复，避免顺手重构无关路径。
4. 添加或更新回归测试；无法建立自动化入口时记录原因并采用有效替代验证。
5. 运行相关验证，检查输出与退出码。
6. 检查影响范围；安全、协议、持久化或公共接口变更触发额外 review。

不强制每个 bug 机械执行完整 RED/GREEN/REFACTOR；已稳定复现且适合隔离测试的缺陷可使用 `wuyong-tdd-slice`。

## 边界

- 普通仓库内修改由用户原始工程指令授权；Path Boundary 和 `no_touch` 仍有效。
- raw log、trace、截图和完整命令输出只在确需持久化时写入 `ARTIFACT_ROOT`。
- 只有用户显式选择 Superpowers 时才加载 external adapter；provider 不得扩大路径、凭据、网络、commit、push 或发布权限。
- 实际验证证据统一交给 Verification Gate；未运行验证不得声明完成。

```bash
bash wuyong-task-wizard/internal-modules/wuyong-bugfix-discipline/scripts/self-test.sh
python3 scripts/run_bugfix_discipline_selftest.py
```
