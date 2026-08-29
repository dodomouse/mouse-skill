# Task Context 与 Artifact Provenance

本文描述持久化 Task Context 与临时 Agent Map Context 的边界，不定义新的任务生命周期。

普通 Direct Execution 不加载 Task Context，不创建 task id、Managed snapshot 或 workflow state。
每次 Wizard 激活仍由独立 Session Store 在调用时工作目录的 `codex_context/wizard-sessions` 与
`codex_artifact/wizard-sessions` 保存一组 bounded archive，并只保留 marker 完整的最新三组；该 archive
不提供 resume、CAS、lease 或完成权限。Direct Execution 可按当前 task/assignment 从项目已有 Code Map、Business Map
轻量 `CONTEXT.md` 与 Business Knowledge Review Pack 读取预算受控的 Agent Map Context；它只在
内存和 stdout 存在，不创建、刷新或持久化任何 Map。只有 Managed Workflow admission、项目恢复
或用户明确要求持久化证据时，才启用以下存储能力。

## Agent Map Context

- canonical 实现：`wuyong-task-wizard/internal-runtime/agent-context/`；它是不注册的只读 package。
- 每个 source 绑定 authority、revision/digest、freshness、coverage、query bounds、shown/total、
  truncation reasons 和 gaps；确定性排序后按调用方 token budget 裁剪。
- Code Map、Business Map、Business Knowledge 各自保留事实所有权；Map Context 只是
  non-authoritative projection，不拥有任务完成权限。
- missing/stale/partial/blind/truncated 不能解释为事实不存在；Business Knowledge 只消费已有本地
  Review Pack，不启动 research、BUILD、render、refresh 或网络访问。
- raw evidence、完整 properties、完整 claim/source registry 与 HTML 站点不进入切片。

## 存储边界

- `TASK_CONTEXT_ROOT`：全局轻量项目索引、canonical snapshot、resume、lease、registry 和链接。
- `CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`：摘要、handoff、manifest、claim/source map
  与 artifact links。
- `ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact`：raw log、trace、截图、录屏、JSON dump
  和二进制证据。
- `KNOWLEDGE_ROOT`：全局 proposal-first 知识；未经治理不得宣称 verified。
- Wizard Session Store：工作目录内 `codex_context/wizard-sessions` 与
  `codex_artifact/wizard-sessions` 的最近三组 bounded archive；与 Managed roots 分 namespace、分权威。

Raw evidence 不得复制进 Markdown context。Context 只保存摘要、完整性信息和可追溯链接。
恢复默认只加载 canonical snapshot 的最小 bootstrap；raw evidence 按链接且按需读取，不加载
完整历史或全部 Skill 文档。

## Canonical owner

- Task Context：`wuyong-task-wizard/internal-modules/wuyong-task-context/`
- Artifact 与 provenance：`wuyong-task-wizard/internal-modules/wuyong-artifact-provenance/`
- Workflow snapshot binding：`wuyong-workflow-runtime/`
- Agent Map Context：`wuyong-task-wizard/internal-runtime/agent-context/`
- Wizard Session Store：`wuyong-task-wizard/internal-runtime/session-store/`

Artifact Provenance 维护 evidence manifest、claim-evidence map、source links、secret redaction、
artifact integrity、residual risk，以及 `verified|assumption|not_knowledge` 分类。稳定知识默认只形成
proposal；普通任务不会自动沉淀知识。

Correction 仅在用户明确指出错误、同一错误重复发生、存在稳定项目 gotcha，或用户明确要求
沉淀时触发。优先提议写入 `AGENTS.md` managed section、`.agent/gotchas.md` 或项目知识库；一次
偶发命令失败不会升级为长期规则。

## 平台安全

POSIX snapshot 使用 anchored `dir_fd`、no-follow 与原子替换。Windows snapshot 使用逐级
verified parent handle、reparse-point 拒绝、named mutex、CAS 与 handle-based atomic replace。
两平台都 fail closed；Resume 只读同一 canonical snapshot，不建立第二份状态。
