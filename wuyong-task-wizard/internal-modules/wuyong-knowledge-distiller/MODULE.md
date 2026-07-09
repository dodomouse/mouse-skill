---
name: wuyong-knowledge-distiller
description: 当用户需要在任务结束后，从 run summary、handoff、evidence manifest 和 artifact links 中提炼稳定知识，并生成 verified、assumptions、not-knowledge 分离的 knowledge-update-proposal 时使用。
---

# wuyong-knowledge-distiller

`wuyong-knowledge-distiller` 把任务结束材料整理成可审核的 `knowledge-update-proposal`，默认不直接写 `KNOWLEDGE_ROOT`。

## 优先入口

- 知识提炼模板：`templates/knowledge-distillation-template.md`
- 路由审计：`wuyong-knowledge-router`
- 证据审计：`wuyong-evidence-guardian`

## 核心约束

- 默认不直接写 `KNOWLEDGE_ROOT`。
- 默认只生成 knowledge-update-proposal。
- verified、assumptions、not-knowledge 必须分开。
- 没有证据支撑的内容不能写入 verified。
- raw logs、截图、trace、JSON 不进入长期知识库。
- 敏感资料不得写入未授权知识库。
- secret、token、cookie、password、private_key 不得写入 proposal。
- proposal 必须绑定 evidence manifest 或 artifact links。

## 标准流程

1. 读取 run summary、handoff、evidence manifest、artifact links。
2. 提取候选知识。
3. 按 verified / assumptions / not-knowledge 分类。
4. 检查安全边界和写入目标。
5. 检查是否包含 secret 或敏感资料误路由。
6. 生成 knowledge-update-proposal。
7. 交给 `wuyong-knowledge-router` 和 `wuyong-evidence-guardian` 审核。

## 按需读取

- `references/README.md`：需要判断 verified、assumptions、not-knowledge 或 safety notes 时读取。
- `templates/knowledge-distillation-template.md`：需要生成知识提炼报告或 proposal 草稿时使用。

## 交付与验证

最终交付必须包含 sources、verified、assumptions、not-knowledge、evidence links、safety notes、proposed knowledge root、blockers 和 review required。

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-knowledge-distiller/scripts/self-test.sh
```
