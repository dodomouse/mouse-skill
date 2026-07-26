# Legacy Profile Normalization

旧 profile 仅用于输入归一化：

- `lite`：兼容旧的小任务并行提示；
- `full`：兼容旧的长任务并行提示；
- `ultra`：兼容旧的显式高并行提示。

归一化后只保留委派提示。实际决策只有：

```yaml
delegation: single-agent | parallel-independent
real_parallel_required: false
```

宿主不能真实委派时默认 `single_agent_fallback`；只有用户明确把真实并行设为硬前提时阻断。
