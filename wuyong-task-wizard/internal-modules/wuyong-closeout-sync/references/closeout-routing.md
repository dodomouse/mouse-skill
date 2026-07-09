# Closeout Routing

| 上游阶段 | closeout 动作 |
| --- | --- |
| 健康检查完成 | closeout report only |
| 阶段完成 | closeout sync |
| bug 修完 | bugfix report + closeout sync |
| TDD slice 完成 | tdd report + closeout sync |
| playdown final summary | closeout sync |
| orphan takeover | takeover report + closeout sync |
| 知识候选 | knowledge distiller / knowledge router |
| 最终交付物生成 / 外部文件输出 | Final Output Persistence Gate + artifact copy/link + context required files + blocked if `final_response_allowed: false` |

所有 wizard 分支最终输出前都要经过 internal closeout checkpoint。默认只读盘点，除非用户通过中文编号选项授权写入。
