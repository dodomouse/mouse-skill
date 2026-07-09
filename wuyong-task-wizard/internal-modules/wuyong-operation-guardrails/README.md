# wuyong-operation-guardrails

## 定位

执行前的 git / path / shell 操作防护。

## 适用场景

- 准备执行写文件、删除、移动、安装、git 或 shell 操作前。
- 需要确认 allowed_paths / no_touch_paths。
- 需要防止 sensitive material 资料进入未授权 GitHub 或 Markdown-only context。

## 不适用场景

- 纯只读问题回答。
- 用户没有提供 action 或 command。
- 已明确由更强外部安全系统拦截的操作。

## 输入

- `IMPLEMENTATION_ROOT`
- `CONTEXT_ROOT`
- `ARTIFACT_ROOT`
- `KNOWLEDGE_ROOT`
- `ACTION_OR_COMMAND`
- `ALLOWED_PATHS`
- `NO_TOUCH_PATHS`

## 输出

- guardrail decision：allow / block / needs_user_decision。
- risk review。
- decision-request，如需要用户确认。
- 执行后的 command、scope、evidence 摘要。

## 与其他 wuyong skill 的关系

- 配合 `wuyong-evidence-guardian` 防止 raw evidence 写入 Markdown-only context。
- 配合 `wuyong-knowledge-router` 防止 sensitive material 误路由。
- 可作为 `wuyong-task-playdown` Worker 执行前 gate。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-operation-guardrails/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-operation-guardrails\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-operation-guardrails/scripts/self-test.sh
```
