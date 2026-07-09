# wuyong-habit

`wuyong-habit` 是 canonical habit internal module，内部提供 `lite`、`full`、`ultra` 三种 execution profile。旧的 `wuyong-habit-lite`、`wuyong-habit-full`、`wuyong-habit-ultra` 保留为兼容信号，并严格映射到 canonical module + forced profile。

核心实现位于 `scripts/habit_concurrency.py`、`scripts/habit_gate.py`、`scripts/habit_agent_cleanup_gate.py` 和 `scripts/habit_runtime_registry.py`。本目录只描述 canonical contract，不复制三套 planner。

## 安装边界

本目录不作为可见 skill 安装。安装或更新请使用根级 `wuyong-task-wizard`；本 module 由 wizard 内置加载。

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-habit/scripts/self-test.sh
```
