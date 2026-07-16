# Bugfix Routing

- ambiguous bug -> wuyong-task-wizard / wuyong-hmex-intake
- unknown failure -> wuyong-diagnose-loop
- known bug with acceptance and suitable isolated behavior -> optional wuyong-tdd-slice
- risky operation -> wuyong-operation-guardrails
- evidence unclear -> wuyong-evidence-guardian
- knowledge after fix -> wuyong-knowledge-distiller
- large multi-stage bug -> native Codex + Managed Workflow / wuyong-task-playdown when coordination is actually required

## Routing Notes

- 只有缺失信息会实质影响正确性或触及高风险边界时才提问；其余情况按仓库约定继续。
- 默认先稳定复现、收集证据、定位根因，再做最小安全修复与回归验证。
- 涉及 no-touch path、destructive action 或越权路径时先输出 guardrail decision。
- 不能把 partial、blocked 或 unverified 写成 pass。
