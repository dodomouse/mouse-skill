---
summary: "运行 wuyong-codereview 并整理 closeout evidence。"
read_when:
  - "任务完成前做 closeout review"
  - "提交前运行 Codex 二次 review"
---

# /closeout-review

目标：在任务收口前运行 advisory Codex review，并把结果并入最终证据。

执行：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/codex_review.py --dry-run
python3 wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/codex_review.py --parallel-tests "<focused test command>"
```

要求：

- 默认不使用 yolo；只有显式 `--yolo` 或 `AISKILL_CODEX_REVIEW_YOLO=1` 才启用危险 bypass。
- finding 必须回到真实代码路径和邻近文件验证。
- 如果接受 finding 并修改代码，重新跑 focused tests 和 review。
- 最终报告列出 accepted findings、rejected findings、review 命令、验证命令和剩余风险。
