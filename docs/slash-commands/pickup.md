---
summary: "从仓库规则、文档索引、git/task-context/codexmgr 状态恢复任务上下文。"
read_when:
  - "开始承接当前仓库工作"
  - "需要 pickup 当前任务"
---

# /pickup

目标：快速恢复当前任务事实，并给出接下来 2-3 个动作。

执行顺序：

1. 读取 `README.md` 和 `AGENTS.md`。
2. 运行 `python3 scripts/docs_list.py --match "<当前任务关键词>"`，按 `read_when` 只读必要文档。
3. 读取 `git status --short --branch`、当前分支和最近本地改动。
4. 如存在 task-context 编号，先走 `wuyong-task-context preflight` / resume 协议。
5. 如存在 codexmgr / tmux / 后台会话，只做只读状态盘点。
6. 汇总最近验证命令和结果。

输出：

- 当前目标和范围
- 已知工作区状态
- 已读文档与原因
- 最近检查/阻塞
- 接下来 2-3 个最小动作
