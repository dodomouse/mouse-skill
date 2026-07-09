# wuyong-correction-memory

## 定位

`wuyong-correction-memory` 是 `wuyong-task-wizard` 的内部能力，用于把用户明确指出的 Codex 错误、误解、越权、漏读上下文、路径猜测、重复犯错、验证不足或错误执行策略沉淀为 correction memory，并在后续任务 preflight 中召回，生成 Avoidance Checklist。它同时提供轻量 self-improving 记录工具，统一管理 correction、error、feature request 和 task reflection。

用户不需要单独选择这个 skill；公开入口仍然是：

```text
使用 $wuyong-task-wizard
```

## 适用场景

- 用户说“你错了”“不是这个意思”“下次不要”“又犯了”“不要再”“记住”“以后遇到这种情况”。
- 用户说 “No, that's wrong”、“Actually”、“You're wrong”、“Don't do that again”、“Remember this”、“Next time”。
- Codex 漏读 README / AGENTS / docs / prior summary。
- Codex 猜路径、越权写入、跳过 Root Layout Detection。
- Codex 未验证就声称完成，或把 partial / blocked 说成 pass。
- Codex 在 long task / playdown 中完成一段就停下，未按 gate -> recovery -> dispatch next 继续推进。
- 命令、工具、测试、依赖或环境失败，需要记录脱敏后的失败经验。
- 用户提出长期能力诉求，例如“以后希望……”“能不能增加……”“我想要……”。
- 压缩后回答缺失关键细节、用户指出“你漏看了原文”或“这个不能压缩”、子 Agent 重复读同一批文件、代码审查漏掉上下游影响，或 resume 加载太多 / 漏掉关键上下文。
- 重要任务结束，需要记录 self-reflection 和晋升候选。

## 与外部 self-improvement 类 skill 的关系

本 skill 参考 self-improvement 类 skill 的成熟模式：ledger、structured entry、correction trigger、promotion、duplicate / recurrence、preflight review 和 optional reminder。

本仓不 vendor 外部第三方源码，不复制第三方 hooks、脚本或目录结构。`.learnings/` 只作为外部参考，不是 Wuyong 默认落点。Wuyong 默认落点是 `TASK_CONTEXT_ROOT/self-improving/`。

## 默认流程

1. Capture：用户纠错时先更新当前理解，整理 correction candidate。
2. Error / Feature / Reflection：命令失败、长期能力诉求和任务结束反思分别写入 `errors.md`、`feature-requests.md`、`reflections.md`。
3. Recall：wizard preflight 只读检索 HOT / WARM memory、相关 correction 和 unresolved error。
4. Avoid：生成 Avoidance Checklist，并作为当前任务 guardrail。
5. Promote：closeout 时生成 promotion proposal。
6. Discard：正常需求变化、一次性澄清、不可复用材料或含敏感原文的材料不写长期记忆。

## Self-Improving 目录

默认目录：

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

- HOT：`memory.md`，每次任务开始默认加载，必须短小。
- WARM：`projects/` 和 `domains/`，按项目名、任务类型或领域关键词加载。
- COLD：`archive/`，默认不加载，只在追溯问题或维护时读取。

## 工具用法

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py init
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py log-correction --summary "不要未验证就声明完成" --area verification-gap
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py log-error --command "npm test" --exit-code 1 --symptom "test failed"
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py log-feature --request "希望 wizard 启动时自动读取历史纠错"
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py log-reflection --task "self-improving closeout" --result completed
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py preflight --project aiskill --domain codex
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py postflight --run-id run-20260508-200000-cst
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/context_correction_proposal.py record --task-context-root <TASK_CONTEXT_ROOT> --case "这个不能压缩" --message "必须召回原文"
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/context_correction_proposal.py summary --task-context-root <TASK_CONTEXT_ROOT>
```

测试或授权独立目录时使用：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/tool.py --memory-root /tmp/self-improving init
```

## 脱敏

写入前必须脱敏 password、token、secret、api key、Authorization、cookie、set-cookie、private key、access key、refresh token、GitHub/GitLab token、JDBC password 和 mysql/postgres/redis 连接串密码。无法判断是否敏感时只写摘要或截断。

## 存储边界

- 当前任务材料可进入 current-run context，但 `CONTEXT_ROOT` 是 Markdown-only。
- raw evidence 只进入 `ARTIFACT_ROOT`，不进入 Markdown context。
- 项目级稳定纠错规则优先生成 project `AGENTS.md` proposal。
- 上下文压缩相关失败经验默认只写 `TASK_CONTEXT_ROOT/self-improving/corrections.md` 或 `feature-requests.md` proposal；不会直接修改 `AGENTS.md` 或 `SKILL.md`。
- `KNOWLEDGE_ROOT` 默认只生成 knowledge-update-proposal。
- 真实写 `AGENTS.md`、README、docs、`CONTEXT_ROOT` 或 `KNOWLEDGE_ROOT` 前，必须用户编号确认。

## 可选提醒机制

可以在团队自己的 agent 启动流程中提醒“先 recall correction memory”，但本 skill 默认不安装 hook、不监听用户提示、不读取工具输出，也不修改全局 agent 配置。

## 自检

macOS：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/macos/self-test.sh
python3 scripts/run_self_improving_selftest.py
```

Linux：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/linux/self-test.sh
python3 scripts/run_self_improving_selftest.py
```

Windows 11 PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File .\wuyong-correction-memory\scripts\windows\self-test.ps1
py -3 scripts\run_self_improving_selftest.py
```
