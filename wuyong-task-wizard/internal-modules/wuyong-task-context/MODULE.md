---
name: wuyong-task-context
description: Managed Workflow admission 后按需启用的 project-local 安全快照、CAS 与恢复能力。
---

# wuyong-task-context

这是 `wuyong-task-wizard` 的内部持久化模块，不是公开入口，也不是第二套状态机。
`wuyong-task-resume` 只读本模块的 canonical snapshot，校验后回到 Wizard 生命周期。

## 激活边界

只有同时满足以下条件时才加载并允许首次写入：

- Wizard 已选择 Managed Workflow；
- Workflow Admission 为 `contract-required|full-runtime`；
- `task_persistence_required=true`；
- Path/Policy Gate 已允许 project-local runtime roots。

Direct Execution、`control-only` 和未通过 admission 的请求不加载本模块，不分配 task id，也不创建
Managed snapshot/workflow state。Wizard Session Store 可独立创建 roots 和最近三组 bounded archive，
但不能调用本模块或充当 resume source。`blocked` 与 `route-not-ok` 必须保持本模块零写。

## Canonical 状态

唯一当前快照固定为：

```text
<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md
```

关联的 canonical workflow state 固定为：

```text
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json
```

新写快照 schema 是 `wuyong-project-task-context/v4`。v3 只允许安全读取和显式迁移，
不能由旧 CLI 或无绑定 direct save 覆盖。项目、task、route、slice、workflow、run、state
path 和 state bytes digest 必须保持一致；跨 namespace 重放必须在写入前失败。

## Managed binding 与 CAS

写入能力只沿以下链路产生：

```text
managed route packet
  -> workflow admission + checkpoint admission
  -> checkpoint driver 安全重读 canonical workflow state
  -> workflow checkpoint binding
  -> process-local TrustedPersistenceBinding
  -> exclusive create 或 revision + full Markdown digest CAS
```

trusted persistence binding 不能从 CLI、JSON 或环境变量注入，也不能持久化。它用于 fail-closed API
discipline，不是用户确认、Policy 往返或抵御同进程任意 Python introspection 的安全令牌；
Workflow admission 后由 checkpoint driver 自动产生。首次保存必须 exclusive
create；更新必须携带最近一次成功 save/resume 返回的 `revision` 与完整 Markdown
`digest`。写入在同目录 flush/fsync、完整回读校验后原子替换；冲突或失败保留旧快照。

更新时，既有 current snapshot 是 historical CAS base：其 schema/envelope、revision 与完整
Markdown digest 仍必须完整通过校验，但若 Workflow 已合法推进，不再要求该历史快照记录的
workflow-state hash 仍与 live canonical state 相同。checkpoint driver 提供的新 state 必须是
当前 canonical state，新候选在写入前严格绑定它；原子替换后的 current snapshot 还会再次按
当前 canonical state 做完整引用校验。错误 state 在进入保存前失败，错误 CAS 在替换前失败，
两者都不改写旧快照。

checkpoint 入口：

```text
wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/wizard_context_checkpoint.py
```

## 安全存储

- POSIX：anchored `dir_fd`、`O_NONBLOCK|O_NOFOLLOW`、directory `flock`、inode
  revalidation 和 atomic replace。
- Windows：verified-parent handles、reparse-point rejection、拒绝
  `FILE_SHARE_DELETE` 的祖先句柄、named mutex 和 handle-based atomic replace。
- 控制文件统一由 `scripts/secure_control_file.py` 安全读写；读取绑定对象与祖先 identity，写入还要求
  authorized root、canonical relative path、bounded bytes、exclusive create 或 digest CAS，并使用
  anchored temporary file + atomic replace。symlink、junction、reparse point、special file、路径交换
  和 identity drift 均 fail closed。
- 缺少平台所需安全原语时返回 `unsupported secure snapshot platform`；不得退化为
  check-then-open 或用户目录 fallback。

每次 resume/list/validate 都重新打开 snapshot 与 workflow state。workflow state 不得超过
16 MiB，必须是 regular file，并对本次读取 bytes 重算 SHA-256。该 digest 是完整性绑定，
不是签名、HMAC、nonce 或 freshness 证明。

## 最小恢复加载

`scripts/resume_load_plan.py` 是恢复加载策略的单一实现，输出必须为：

```yaml
resume_bootstrap: minimal
raw_evidence_loaded_by_link_only: true
load_additional_context_on_demand: true
full_history_default: false
all_skill_documents_default: false
```

恢复先读取并校验 current snapshot、workflow binding、workspace drift、lease/并发状态与必要
artifact links；其他上下文按需加载。raw logs、trace、截图、录屏、完整 JSON 和二进制只由
links 指向 `ARTIFACT_ROOT`，不得嵌入 Markdown snapshot。

自动选择只使用 coherent workflow/run identity；半对 identity 不参与 dominance。损坏 inventory
entry 进入 diagnostics，不阻断唯一有效 dominant snapshot。恢复载荷必须由
`scripts/wizard_resume_preflight_bridge.py` 转换为 `not_run` verification actions 与
CAS-bound checkpoint update action，不能只透传字段或声称验证已跑。

## Lease、Registry 与 Links

- Managed Workflow 的唯一恢复 source of truth 是 project-local current snapshot。
- lease 或等价并发保护必须阻止两个 writer 同时更新同一 task/workflow namespace。
- registry 只保存轻量索引和 canonical links，不能复制 workflow state 或建立第二套状态机。
- artifact link 必须指向当前项目 `codex_artifact`，并由 Artifact Provenance 校验 manifest
  和 integrity；worker result、cache 或 link 本身不是完成证据。
- 不提供六位 task index、global task queue、standalone lease 命令或 correction lifecycle。
  历史数据只能由显式离线迁移工具读取；本 Module 不暴露兼容写路径。

## 完成权限

snapshot 仅在 Verification Gate 已给出 `pass`、completion decision 为 `completed`、没有
pending/blocker 且 acceptance matrix 全部为 `pass` 时，才能写 `completed|closed`。
workflow state 同时必须为 `closed_done` / `done`。snapshot、resume、worker result、cache
或 checklist 不能自行证明完成。

## 验证

```powershell
py -3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/resume_load_plan_selftest.py
powershell -NoProfile -ExecutionPolicy Bypass -File wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/windows/self-test.ps1
```

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/resume_load_plan_selftest.py
bash wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/self-test.sh
```
