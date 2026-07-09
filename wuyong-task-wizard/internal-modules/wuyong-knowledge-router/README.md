# wuyong-knowledge-router

## 定位

判断任务产出应进入 `CONTEXT_ROOT`、`ARTIFACT_ROOT`、`KNOWLEDGE_ROOT` proposal、discard 或 blocked。

## 适用场景

- 区分任务过程材料和稳定知识。
- 判断 raw evidence、Markdown context、artifact links 和 knowledge proposal 的去向。
- 判断 compressed observation、raw artifact 和 compression rule proposal 的去向。
- 防止 sensitive material 材料进入未授权仓库或未授权知识库。

## 不适用场景

- 直接写长期知识库且没有授权。
- 保存 secret、token、cookie、账号密码或私钥。
- 把未验证假设写成知识。

## 输入

- 任务产出、证据、摘要和验证状态。
- `CONTEXT_ROOT`、`ARTIFACT_ROOT`、`KNOWLEDGE_ROOT` 边界。
- 数据分类和保密要求。

## 输出

- 路由决策表。
- `knowledge-update-proposal`。
- artifact links 和 context 摘要建议。
- context compression 路由：raw -> ARTIFACT_ROOT，compressed observation -> CONTEXT_ROOT，stable rule -> proposal。

## 与其他 wuyong skill 的关系

- 接收 `wuyong-evidence-guardian` 的 evidence manifest。
- 接收 `wuyong-code-map`、`wuyong-testcase-normalizer` 的可复用发现。
- 与 `wuyong-habit-lite` 的默认 proposal 策略一致。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-knowledge-router/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-knowledge-router\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-knowledge-router/scripts/self-test.sh
```
