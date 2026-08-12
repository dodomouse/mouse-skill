---
name: wuyong-skill-maintenance
description: 内部确定性 Skill 维护能力：校验 Registry、版本和 capability 一致性，并只读比较外置能力包与上游 Git 的关系。
summary: "Deterministic Skill Registry, version, capability, and upstream-relation maintenance."
---

# Skill Maintenance

`wuyong-skill-maintenance` 是 Wizard 按需加载的内部能力，不是公开入口，也不要求用户记忆模块名。

## 保留能力

- 使用仓库现有 validator/generator 校验公开 Skill、内部 Module、版本、capability 和生成物一致性。
- `scripts/context_governance.py` 计算激活与 catalog always-loaded cost、conditional references、baseline delta，并审计 invocation、Context Pointer、Vocabulary、environment-cache candidate 和 native-capability overlap。Candidate 只供人工审计，不自动删除 instruction。
- `scripts/check_versions.py` 只读比较外置能力包与上游 Git，确定性返回 `equal|ahead|behind|diverged|upstream_unreachable|not_git|not_installed`。
- Git 比较使用临时 object store，不执行 pull、checkout、merge、reset、upgrade、install、commit、push 或 publish。
- 不可访问的 upstream 必须报告 `upstream_unreachable`，不得宣称无更新。
- 第三方能力只记录来源、版本关系和升级建议；不得 vendor 到本仓库。

## 调用边界

普通 Direct Execution 不加载本 Module。仅在用户要求 Skill/Registry/版本审计、仓库维护验证，或 Wizard 识别到外置能力版本检查意图时按需加载。退役版本审计别名只由 Wizard 的中央兼容表归一化，不恢复公开 Skill facade。

## 验证

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-skill-maintenance/scripts/selftest.py
python3 scripts/context_governance.py --format json
python3 wuyong-task-wizard/internal-modules/wuyong-skill-maintenance/scripts/check_versions.py --help
```
