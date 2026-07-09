# wuyong-bugfix-discipline

## 定位

修 bug 专用纪律入口：澄清假设、先复现、定义 success criteria、外科手术式修改、测试优先和证据闭环。

## 适用场景

- 用户明确要修复 bug。
- 已有现象、复现步骤、失败测试、日志或截图，需要先归一成可验证目标。
- 需要把 bug 修复路由到 `wuyong-diagnose-loop`、`wuyong-tdd-slice`、`wuyong-operation-guardrails`、`wuyong-evidence-guardian` 或 `wuyong-knowledge-distiller`。

## 不适用场景

- 需求还不是 bug，应该先用 `wuyong-task-wizard` 澄清。
- 用户只要做大范围重构或新功能。
- 无法复现且用户要求直接声明 pass。

## 输入

- bug phenomenon、known reproduction、environment、logs、screenshots 或 failing test。
- `IMPLEMENTATION_ROOT`、`CONTEXT_ROOT`、`ARTIFACT_ROOT`、`KNOWLEDGE_ROOT`。
- allowed paths、no-touch paths、acceptance 和 stop conditions。

## 输出

- Bugfix discipline report。
- Reproduction、minimal failure、success criteria。
- RED / GREEN、surgical diff、regression。
- Evidence manifest / artifact links。
- pass / partial / blocked / unverified handoff。
- knowledge-update-proposal 候选。

## 与其他 wuyong skill 的关系

- 模糊 bug 先交给 `wuyong-task-wizard` 或 `wuyong-hmex-intake`。
- 未知失败交给 `wuyong-diagnose-loop`。
- 已知 bug 和验收进入 `wuyong-tdd-slice`。
- 风险操作先过 `wuyong-operation-guardrails`。
- 证据边界由 `wuyong-evidence-guardian` 审计。
- 修复后的稳定结论交给 `wuyong-knowledge-distiller`。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-bugfix-discipline/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-bugfix-discipline\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-bugfix-discipline/scripts/self-test.sh
python3 scripts/run_bugfix_discipline_selftest.py
```
