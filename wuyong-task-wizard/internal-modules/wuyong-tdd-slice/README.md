# wuyong-tdd-slice

## 定位

对单个 vertical slice 执行 red -> green -> refactor -> evidence -> handoff。

## 适用场景

- 已有 vertical slice scope、acceptance、evidence 和 rollback。
- 需要先写失败测试或验收断言，再做最小实现。
- `wuyong-task-playdown` Worker 只执行当前 task。

## 不适用场景

- 还没有明确 vertical slice。
- 需要一次性实现多个行为。
- 只有 API smoke，却要宣称 UI / E2E pass。

## 输入

- `PROJECT`
- `IMPLEMENTATION_ROOT`
- `CONTEXT_ROOT`
- `ARTIFACT_ROOT`
- `KNOWLEDGE_ROOT`
- slice scope、acceptance、evidence、rollback

## 输出

- TDD slice report。
- 测试命令和输出摘要。
- evidence manifest 或 artifact links。
- pass / partial / blocked / unverified handoff。

## 与其他 wuyong skill 的关系

- 接收 `wuyong-vertical-slice-planner` 的 vertical slice。
- 配合 `wuyong-evidence-guardian` 分流 raw evidence。
- 在 playdown Worker 中遵守 `wuyong-task-playdown` one-shot 规则。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-tdd-slice/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-tdd-slice\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-tdd-slice/scripts/self-test.sh
```
