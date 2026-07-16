# Closeout Routing

| 上游阶段 | closeout 动作 |
| --- | --- |
| Direct healthcheck / bugfix / small task | concise result；closeout artifact not required |
| 阶段完成 | closeout sync |
| bug 修完 | bugfix report + closeout sync |
| TDD slice 完成 | tdd report + closeout sync |
| playdown final summary | closeout sync |
| orphan takeover | takeover report + closeout sync |
| 知识候选 | knowledge distiller / knowledge router |
| 持久化最终交付物 / 外部文件输出 | Final Output Persistence Gate + artifact copy/link + context required files |

只有 Managed/persisted、publish 或 knowledge 分支经过 closeout checkpoint。普通 Direct Execution 直接由 Verification Gate 收口。
