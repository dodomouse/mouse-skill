---
name: wuyong-operation-guardrails
description: 当用户需要在执行 git、path 或 shell 操作前进行防护审查，阻止强推、危险删除、越权路径写入、敏感资料误入未授权仓库或 raw evidence 污染 Markdown context 时使用。
---

# wuyong-operation-guardrails

`wuyong-operation-guardrails` 在执行前审查 git / path / shell 操作，输出 allow / block / needs_user_decision。

## 优先入口

- 决策模板：`templates/guardrail-decision-template.md`
- 路径与证据规则：`wuyong-knowledge-router`、`wuyong-evidence-guardian`
- 交互会话控制规则：`references/interactive-session-control.md`
- 长任务执行前：`wuyong-task-playdown`

## 核心约束

- 不允许 force push。
- 不允许 `git reset --hard`，除非用户明确授权并且只在允许仓库内。
- 不允许 `git clean -fdx`，除非用户明确授权并且先列出影响范围。
- 不允许危险删除，例如删除根目录或用户数据目录。
- 不允许删除用户数据目录。
- 不允许修改禁止目录。
- 不允许把敏感资料写入未授权 GitHub。
- 不允许把 raw evidence 写入 Markdown-only context。
- `tmux send-keys`、向交互式 Codex/Claude/REPL/TUI 发送 Enter、确认选项、Ctrl+C、Ctrl+D、Ctrl+Z、粘贴命令或审批提示，都视为可能改变外部进程状态的操作；控制键、中断信号、`SIGINT`、`CTRL_BREAK_EVENT`、`kill`、`taskkill`、`Stop-Process` 和 `GenerateConsoleCtrlEvent` 默认 block，不能由 agent 注入到未知或外部 session。
- 只读 `tmux list-sessions`、`tmux list-windows`、`tmux capture-pane -p` 可用于 takeover 现场重建；捕获到的 scrollback 若包含日志、token、cookie 或敏感数据，必须按 raw evidence 处理。
- 不允许自动批准交互提示、权限请求、安装、删除、提交、推送或远程操作；必须输出 `needs_user_decision`。
- 所有写操作必须落在 allowed_paths。
- 任何 destructive action 必须先输出 risk review，并等待用户确认。
- shell、git、browser、tmux、REPL、TUI 或外部 agent session 操作前必须检查 careful_mode / freeze_mode。
- freeze_mode active 时，任何范围外写入、状态改变或不匹配的交互动作必须 `block`。
- careful_mode active 时，高风险动作必须 `needs_user_decision`；不能用概括性授权绕过。

## 标准流程

1. 读取 `IMPLEMENTATION_ROOT` / `CONTEXT_ROOT` / `ARTIFACT_ROOT` / `KNOWLEDGE_ROOT`。
2. 读取 allowed_paths / no_touch_paths。
3. 检查 git status、branch、remote。
4. 检查待执行命令是否包含危险操作。
5. 检查 careful_mode / freeze_mode，并分类 action_class。
6. 识别 destructive action。
7. 对 shell、browser、tmux、REPL、TUI 和外部 agent session 区分 read-only、state-changing、destructive、data-exfiltration 风险。
8. 输出 guardrail decision：allow / block / needs_user_decision。
9. 对 needs_user_decision 生成 decision-request。
10. 执行后记录 command、scope、evidence。

## 按需读取

- `references/README.md`：需要判断 allowed_paths、no_touch_paths、sensitive material 或 Markdown-only context 时读取。
- `references/interactive-session-control.md`：需要操作 tmux、交互式终端、外部 Codex/Claude session、REPL、TUI、审批提示或长期 worker 会话时读取。
- `references/careful-freeze-checks.md`：需要判断 careful_mode / freeze_mode 对 shell、git、browser、tmux、REPL 或 TUI 动作的影响时读取。
- `templates/guardrail-decision-template.md`：需要输出 guardrail decision 时使用。

## 交付与验证

最终交付必须说明 command/action、scope、allowed paths、no-touch paths、风险分类、decision、所需用户确认和 evidence。

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-operation-guardrails/scripts/self-test.sh
```
