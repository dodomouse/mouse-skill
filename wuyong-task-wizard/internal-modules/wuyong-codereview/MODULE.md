---
name: wuyong-codereview
description: Codex native 风险驱动 review：只在高影响变更强制独立审查，并保留可追溯 finding。
---

# wuyong-codereview

默认使用 Codex native review 能力。

## 强制独立 review 的条件

- 跨模块重构或大范围 diff；
- 公共接口、协议或持久化格式改变；
- 并发、资源生命周期、安全、认证或权限相关修改；
- 数据迁移；
- 准备发布/合并；
- 用户明确要求完整 review。

普通小修改不因流程完整性额外阻塞；实现者仍需检查 diff 和相关验证。

reviewer context 使用 fresh-minimal：任务目标、diff summary、changed files、acceptance、验证结果、风险与 evidence links。finding 必须说明影响链和证据，结论不足时标记 `INCONCLUSIVE`。raw logs 只在需要归档时进入 `ARTIFACT_ROOT`。

仅由 `wuyong-task-wizard` 在命中上述风险条件或用户明确要求时触发独立 Review。Review 意见必须先验证代码库事实，再决定接受、修改或反驳；Review 不能替代 Verification Gate，也不能扩大读取、写入、凭据、commit、push 或发布权限。

```bash
bash wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/self-test.sh
python3 scripts/run_codereview_selftest.py
```
