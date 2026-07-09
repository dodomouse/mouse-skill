# Bugfix Routing

- ambiguous bug -> wuyong-task-wizard / wuyong-hmex-intake
- unknown failure -> wuyong-diagnose-loop
- known bug with acceptance -> wuyong-tdd-slice
- risky operation -> wuyong-operation-guardrails
- evidence unclear -> wuyong-evidence-guardian
- knowledge after fix -> wuyong-knowledge-distiller
- large bug -> wuyong-task-playdown plan-only

## Routing Notes

- 信息不足时先生成 preflight，不直接修。
- 能复现后再进入修复。
- 涉及 no-touch path、destructive action 或越权路径时先输出 guardrail decision。
- 不能把 partial、blocked 或 unverified 写成 pass。
