# Closeout Routing

| 上游阶段 | closeout 动作 |
| --- | --- |
| Direct healthcheck / bugfix / small task | concise result；closeout artifact not required |
| Managed Workflow 完成 | closeout sync |
| resume 路径完成 | handoff / summary / manifest + closeout sync |
| publish | Publish Package Gate + closeout sync |
| 显式 knowledge sync | knowledge distiller / knowledge router + proposal |
| 持久化最终交付物 / 外部文件输出 | Final Output Persistence Gate + artifact copy/link + context required files |

只有 Managed/persisted、publish 或 knowledge 分支经过 closeout checkpoint。普通 Direct Execution 直接由 Verification Gate 收口。
