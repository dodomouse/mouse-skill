# wuyong-hmex-intake

## 定位

把松散需求整理为 Human / Machine / Evidence / eXception 输入卡，并生成可执行 work order 和 exit contract。

## 适用场景

- 需求不完整，需要先补齐目标、边界和证据。
- 需要把自然语言请求转成 work order。
- 需要明确 blocked、unverified 或 decision request。

## 不适用场景

- 已经有完整执行计划且无需 intake。
- 需要直接修改业务代码。
- 需要保存 raw evidence 到 Markdown context。

## 输入

- 用户目标和约束。
- 仓库、路径、权限和工具环境。
- 验证要求、证据位置和异常边界。

## 输出

- HMEX 四栏输入卡。
- work order。
- exit contract：完成条件、停止条件、blocked 条件和验收证据。

## 与其他 wuyong skill 的关系

- 可把输出交给 `wuyong-vertical-slice-planner` 拆分。
- 可把证据要求交给 `wuyong-evidence-guardian`。
- 可把长期结论交给 `wuyong-knowledge-router`。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-hmex-intake/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-hmex-intake\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-hmex-intake/scripts/self-test.sh
```
