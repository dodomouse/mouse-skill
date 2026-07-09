# Shell Policy

shell 命令按风险分为 readonly、local validation、write/process-changing、destructive。

destructive 默认 block；write/process-changing 默认 needs_user_decision，除非路径和授权明确。
