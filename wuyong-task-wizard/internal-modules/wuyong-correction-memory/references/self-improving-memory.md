# Self-Improving Memory Protocol

本协议把 `wuyong-correction-memory` 从单一 correction ledger 扩展为统一的 self-improving 记录入口：correction、error、feature request、reflection 都落到同一个轻量记忆根，并由 `wuyong-task-wizard` / `wuyong-task-context` 在任务前后按需读取。

## 默认根目录

默认根目录优先复用 task context 约定：

```text
TASK_CONTEXT_ROOT/
  self-improving/
    memory.md
    corrections.md
    errors.md
    feature-requests.md
    reflections.md
    index.md
    projects/
    domains/
    archive/
```

解析顺序：

1. `--memory-root` 或 `WUYONG_SELF_IMPROVING_ROOT`：精确 self-improving 根。
2. `--task-context-root`、`WUYONG_TASK_CONTEXT_ROOT`、`TASK_CONTEXT_ROOT`：先按 task-context 规则解析，再追加 `self-improving/`。
3. `CODEX_HOME/wuyong-task-context/self-improving`。
4. `$HOME/.codex/wuyong-task-context/self-improving`。

不要在项目根目录直接创建 `.learnings/`。外部 `.learnings` 设计只作为参考，不是 Wuyong 默认落点。

## HOT / WARM / COLD

| 层级 | 位置 | 加载策略 | 维护规则 |
| --- | --- | --- | --- |
| HOT | `memory.md` | 每次任务开始默认加载 | 建议不超过 100 行，只放跨任务必须遵守的短规则 |
| WARM | `projects/<project>.md`、`domains/<domain>.md` | 根据 project、task type、domain keyword 按需加载 | 单文件建议不超过 200 行，保持项目/领域隔离 |
| COLD | `archive/` | 默认不加载，只在追溯问题时读取 | 保存降级、归档或旧 correction，不能静默删除 |

晋升/降级：

- 同类 correction 重复出现 `>= 2` 次：候选晋升为项目级规则。
- 同类 correction 重复出现 `>= 3` 次：候选晋升为 HOT 记忆。
- 30 天未使用：健康检查或维护阶段建议从 HOT 降级到 WARM。
- 90 天未使用：健康检查或维护阶段建议归档到 COLD。
- 删除记忆必须询问用户，或保留可追溯记录。

当前实现自动生成晋升建议，不自动改写 HOT / WARM / COLD；真实晋升必须走 proposal-first 和用户编号确认。

## 记录类型

`corrections.md` 记录用户纠正和 future directive。用户出现“你错了 / 不是这样 / 我之前说过 / 以后不要这样 / 必须 / 不能 / 记住 / 为什么又 / 不要再”等语义时，应作为候选。

`errors.md` 记录命令、工具、测试、依赖、环境和流程失败。只写脱敏摘要、诊断和恢复建议，不写完整 raw output。

`feature-requests.md` 记录长期能力诉求，例如“以后希望…… / 能不能增加…… / 我想要……”。一次性任务要求不写入。

`reflections.md` 记录重要任务结束后的 self-reflection，检查 correction、error、新项目约束、可复用经验、晋升候选、回归检查和文档/skill 更新需求。

## 脱敏规则

写入任何 memory 文件前必须脱敏。必须识别并隐藏：

- `password` / `passwd` / `pwd`
- `token` / `secret` / `api_key` / `apikey`
- `authorization` / `cookie` / `set-cookie`
- `private_key` / `access_key` / `refresh_token`
- GitHub / GitLab token
- mysql / postgres / redis 连接串密码
- JDBC URL 中的 password 参数
- private key block

如果无法判断是否敏感，宁可截断或只保留摘要。

## 工具入口

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py init
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py log-correction --summary "..." --area safety-boundary
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py log-error --command "npm test" --exit-code 1 --symptom "..."
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py log-feature --request "..."
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py log-reflection --task "..." --result completed
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py preflight --project aiskill --domain codex
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py postflight --run-id run-...
```

所有命令支持 `--memory-root <path>` 指向测试或授权记忆根。

## Preflight 输出

preflight 只加载：

- HOT `memory.md`
- 当前 project 的 WARM 文件
- 当前 domain 的 WARM 文件
- 最近 high priority / recurring corrections
- 最近 unresolved / recurring errors

它不会加载 `archive/`，不会读取 raw evidence，也不会替代 README / AGENTS / Root Layout Detection。

## Postflight 输出

postflight 输出：

- 本 run 新增 correction / error / feature / reflection 数量
- 未解决 errors
- 晋升候选
- self-reflection checklist

任务失败时也必须记录失败经验和恢复建议；没有写入授权时输出 proposal 或当前对话摘要。
