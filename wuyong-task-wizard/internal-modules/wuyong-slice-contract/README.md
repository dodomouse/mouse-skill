# wuyong-slice-contract

## 定位

把复杂或持久化请求整理为一个小而可验收的完整 Slice Contract，用于 Managed Workflow、large-playdown、takeover 和 `execution.runtime`。普通任务不加载本 Module；普通 Direct Execution 使用 Wizard 的轻量内存 Scope Lock。

## 适用场景

- 模糊任务需要先压缩成一个可验收目标。
- 多目标任务需要拆成多个顺序 slices。
- 写代码前需要确认 allowed files、no-touch、change budget 和 verification command。
- 大任务需要形成 sequential playdown pipeline。
- Managed Workflow、takeover 或 runtime execution 需要持久化的完整边界。

## 不适用场景

- 已经有完整、单目标、可验证且边界明确的 slice。
- 普通 bugfix、code-analysis、healthcheck 或 small-task 仍处于 Direct Execution。
- 用户只问一个无需持久化的简单事实。

## 输入

- 用户原始请求。
- 允许读取路径、允许写入路径和禁止触碰路径。
- 验收命令或可审查的 `done_when`。
- change budget 和停止条件。
- 用户可见或验证价值 `business_value`、端到端 `vertical_path`、`demo_or_verify` 和 `integration_owner`。
- `dependency_status: ready | blocked`，以及未就绪时的 `blocked_by`。

## 输出

- Slice Contract。
- `business_value`、`vertical_path`、`demo_or_verify` 和 `integration_owner`。
- `dependency_status` 和 `blocked_by`；只有 `ready` 才允许执行。
- `done` / `partial` / `blocked` / `unverified` / `out_of_scope` 等状态。
- 是否允许进入下一 slice。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-slice-contract/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-slice-contract\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-slice-contract/scripts/self-test.sh
```
