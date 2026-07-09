# wuyong-testcase-normalizer

## 定位

把 bug 报告、复现步骤、日志、截图、接口样例或验收说明整理成 normalized testcase、traceability 和 gap report。

## 适用场景

- 需要把零散复现材料转成测试用例。
- 需要判断用例是否 executable。
- 需要标记 needs_clarification、blocked 或 unverified。

## 不适用场景

- 缺少 runner 或 fixture 仍强行标记 pass。
- 把 raw evidence 写入 Markdown-only context。
- 替代真实测试运行。

## 输入

- 复现步骤、输入、预期、实际、环境和证据。
- runner、fixture、command 和 expected output。
- 验收标准和 traceability 目标。

## 输出

- normalized testcase。
- traceability 映射。
- gap report 和 needs_clarification 列表。

## 与其他 wuyong skill 的关系

- 可接收 `wuyong-hmex-intake` 的 Evidence 字段。
- 可把证据交给 `wuyong-evidence-guardian`。
- 可为 `wuyong-vertical-slice-planner` 提供测试验收。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-testcase-normalizer/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-testcase-normalizer\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-testcase-normalizer/scripts/self-test.sh
```
