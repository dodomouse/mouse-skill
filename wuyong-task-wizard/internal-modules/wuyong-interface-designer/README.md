# wuyong-interface-designer

## 定位

在实现前设计 API、CLI、文件格式、数据结构、UI 状态、事件或模块边界 interface contract。

## 适用场景

- 需要先定义 contract 再实现。
- 需要比较 options 并确定 selected design。
- 需要输出 ADR 摘要、兼容性和验收条件。

## 不适用场景

- 已有接口未读取就另起设计。
- 把设计当成已实现。
- 未授权的破坏性接口变更。

## 输入

- 调用方、使用者、数据生命周期和错误边界。
- 现有接口、README、schema 和调用点。
- 兼容性、迁移和测试约束。

## 输出

- interface contract。
- options 与 selected design。
- ADR 摘要、风险和验证方案。

## 与其他 wuyong skill 的关系

- 使用 `wuyong-code-map` 提供现有接口地图。
- 输出可交给 `wuyong-vertical-slice-planner` 拆分实现。
- 证据由 `wuyong-evidence-guardian` 维护。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-interface-designer/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-interface-designer\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-interface-designer/scripts/self-test.sh
```
