---
name: wuyong-tdd-slice
description: Codex native 风险适配测试规则：适合时测试先行，不适合时采用等效有效验证。
---

# wuyong-tdd-slice

本 module 提供 native、非机械化的测试设计规则。

## 适合 TDD

- 协议解析、算法、数据转换、状态机和版本兼容；
- 已稳定复现的缺陷；
- 边界条件复杂且存在可行单元测试入口的业务逻辑。

先写能因目标行为缺失而失败的测试，再实现最小改动并运行同一验证。

## 不强制严格 TDD

- UI 布局/视觉、探索性原型、构建配置、文档和临时诊断代码；
- 很难隔离的硬件集成；
- 当前系统没有可行单元测试入口的修改。

这些任务仍需有效验证，例如 render check、build、integration smoke、静态检查或人工验收，不要求机械 RED/GREEN/REFACTOR。

行为源码应映射到 `<IMPLEMENTATION_ROOT>/test` 的回归测试、test manifest 或明确 `waived_by_user`；waiver 不能写成 verified。raw output 只在需要持久化时写 `ARTIFACT_ROOT`。

只有用户显式选择 Superpowers 时才加载 adapter；provider 不得扩大路径、依赖、凭据、commit、push 或发布权限。完成权属于 Verification Gate。

```bash
bash wuyong-task-wizard/internal-modules/wuyong-tdd-slice/scripts/self-test.sh
```
