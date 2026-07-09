# wuyong-diagnose-loop

## 定位

失败诊断循环：reproduce -> minimize -> hypothesize -> instrument -> fix -> regress。

## 适用场景

- 测试、构建、UI、接口或 Worker 失败需要先复现再修复。
- 需要区分 environment、test-fixture、product-bug、autotest-bug、unknown。
- 需要把证据交给 `wuyong-evidence-guardian` 审计。

## 不适用场景

- 没有失败现象或复现材料。
- 想跳过复现直接改代码。
- 环境阻塞却要宣称修复成功。

## 输入

- failure summary。
- 复现路径、命令、fixture、环境说明。
- `IMPLEMENTATION_ROOT`、`CONTEXT_ROOT`、`ARTIFACT_ROOT`。

## 输出

- diagnosis report。
- 复现命令和最小 case。
- 假设、观测、修复、回归结果。
- evidence manifest 或 artifact links。

## 与其他 wuyong skill 的关系

- 配合 `wuyong-testcase-normalizer` 整理最小 case。
- 修复进入单 slice 时交给 `wuyong-tdd-slice`。
- 证据由 `wuyong-evidence-guardian` 审计。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-diagnose-loop/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-diagnose-loop\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-diagnose-loop/scripts/self-test.sh
```
