# wuyong-knowledge-distiller

## 定位

任务结束后，把稳定知识从 context / evidence / run summary 中提炼为 knowledge-update-proposal。

## 适用场景

- 已有 run summary、handoff、evidence manifest 或 artifact links。
- 需要把稳定结论与临时任务过程分开。
- 需要生成 verified / assumptions / not-knowledge 分离的 proposal。

## 不适用场景

- 没有证据来源。
- 要直接写长期知识库但缺少用户授权。
- 包含 sensitive material、secret、token、cookie、password 或 private_key 且未完成路由审计。

## 输入

- `CONTEXT_ROOT`
- `ARTIFACT_ROOT`
- `KNOWLEDGE_ROOT`
- run summary
- evidence manifest
- safety notes

## 输出

- knowledge-update-proposal。
- verified / assumptions / not-knowledge 分类。
- evidence manifest 或 artifact links。
- blockers 和 review required。

## 与其他 wuyong skill 的关系

- 交给 `wuyong-knowledge-router` 判断是否能进入 `KNOWLEDGE_ROOT`。
- 交给 `wuyong-evidence-guardian` 检查证据是否足够。
- 可作为 `wuyong-task-playdown` final summary 后的知识提炼阶段。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-knowledge-distiller/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-knowledge-distiller\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-knowledge-distiller/scripts/self-test.sh
```
