# Ultra Compatibility Contract

`ultra` 只作为旧输入中的 `parallel-independent preference`，不代表固定 Agent 数、角色目录或池化调度协议。

```yaml
canonical_skill: wuyong-habit
normalized_profile_hint: ultra
execution_preference: parallel-independent
delegation: single-agent | parallel-independent
real_parallel_required: false
```

实际并发取决于独立 Work Unit、路径冲突、依赖、共享资源、风险和宿主真实委派能力。Worktree 是风险驱动的可选隔离工具。
