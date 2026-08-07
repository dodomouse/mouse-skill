# Managed Workflow admission

Direct Execution 是默认路径。只有显式 workflow/bounded recovery/persistence、跨会话恢复，或多个真实独立且需协调的 work units 才请求 `wuyong-workflow-runtime` admission。

只有 admission 返回 `contract-required|full-runtime` 后才创建状态并加载 Task Context。Workflow/Persistence 字段只在 Workflow Runtime 与 Task Context canonical contracts 维护。
