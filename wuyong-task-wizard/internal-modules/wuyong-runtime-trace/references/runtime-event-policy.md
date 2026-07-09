# Runtime Event Policy

记录允许：工具名称、命令摘要、路径、时间、状态、artifact link、context link。

禁止记录：secret、cookie、token、password、private_key、raw terminal transcript、trace payload、screenshot payload、完整日志 payload。

raw logs / trace / screenshot / terminal transcript 只进入 ARTIFACT_ROOT。
