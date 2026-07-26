# Managed Workflow Integration

旧 Ultra 输入不会自动进入 Managed Workflow。只有跨会话恢复、多阶段持久化、多个真实独立 Work Unit 或用户显式请求 Workflow 时，才由 `wuyong-workflow-runtime` 保存 assignment 和 evidence 状态。

Workflow Runtime 负责 dependency、resume、failure fingerprint 与有界恢复；Runtime Foundation 负责真实委派、Worktree 和冲突检查。宿主无 Subagent 能力时默认 `single_agent_fallback`。
