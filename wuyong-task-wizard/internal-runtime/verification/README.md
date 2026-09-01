# Verification Evidence

`verification_generated_paths` is a non-source post-execution hint only. A source-code suffix is never auto-mapped from that serialized list; generated source needs an explicit `change_scope_map` classification with generator/artifact provenance and is re-audited by Scope.

本目录保存 Wizard 的 Verification 执行合同与 evidence 数据合同，不定义独立认知方法或公开 Skill。

生产入口：

```bash
python foundationctl.py verification run-and-evaluate \
  --contract verification.json \
  --repository-root <repository> \
  --cwd <repository>
```

`repository_root` 由调用入口单独提供，不属于 execution contract 的授权字段。入口只允许显式 argv 的仓库验证命令 profile，拒绝 shell 拼接、inline eval、meta-execution、Git 写入、发布/生产/凭据/系统配置和破坏性命令。

该入口在同一受信任 Python 进程中严格校验 execution contract、执行 planned `argv`、采集完整输出、运行显式确定性 oracle、复验 evidence hash，并调用 Verification Gate。入口拒绝未知的顶层或 command 字段、`command` alias，以及调用方预填的 `command_results` 或 `evidence`。

canonical `run-and-evaluate` 自己运行命令、校验 evidence digest 并判定结果；CLI、Codex 与 Host adapter 使用相同结构化证据即可 `pass`。高风险分类会建议 fresh independent review；宿主不支持时使用 self review、targeted tests 和 residual-risk note。只有当前用户明确把独立 reviewer 设为验收条件时，缺失最终 Diff 上的 fresh review 才阻断完成。

Direct Execution 不传 `--evidence-root`，入口使用系统临时目录，并在 Gate 判定和 hash 复验完成后删除 evidence。Scope Session 同样位于仓库外临时目录并在命令后审计时清理，不进入项目源码或 Git。

Managed Workflow 需要保留原始 evidence 时，必须同时传入受控边界：

```bash
python foundationctl.py \
  --artifact-root <ARTIFACT_ROOT> \
  verification run-and-evaluate \
  --contract verification.json \
  --repository-root <repository> \
  --cwd <repository> \
  --evidence-root <ARTIFACT_ROOT/verification>
```

`artifact_root` 必须解析到 `<repository_root>/codex_artifact` 内，`evidence_root` 必须继续位于该 `artifact_root` 内；execution contract 不能授权外置 Evidence 路径。`timeout_seconds` 必须为有限正数且不超过 3600 秒。每次运行使用绑定 verification context、command id 和唯一 run nonce 的 exclusive-create 文件名，不覆盖历史 evidence。

已准入的 Managed Workflow 可在保留原始 evidence 后持久化 Verification Gate 拥有的不可变结果收据。Managed Decision Graph 适配器调用 Gate owner API 生成并校验公开结果投影，通过安全 I/O 写入当前 workflow/run 的固定 `verification-results/` 目录，再借 Workflow Runtime 的修订号 CAS 附加根内 `artifact_links`。后续显式同步会扫描这个有界目录，因此即使收据写入后链接或图提交中断，也能重新校验并补齐；Direct Execution 不加载或写入该收据。

核心约束：

- 完成状态只能是 `pass | partial | blocked | unverified | waived_by_user`。
- `pass` 要求整数 `returncode=0` 和有效 oracle。项目标准 test、lint、typecheck、build、compile、validator 可使用 `exit_code` oracle。
- `output_contains` 与 `json_equals` 仍可用于需要检查具体输出的命令；通用正则 oracle 被禁用，避免 ReDoS。
- 缺少、未知或配置无效的 oracle 只能阻断生产合同或得到 `unverified`。
- 输出超过 runner 上限时保留截断诊断文件。若 `exit_code` 是工具合同的 authoritative oracle，可 `pass` 并报告 warning；输出型 oracle 依赖被截内容时保持 `unverified` 并重跑。
- 裸 `evaluate_verification_gate(payload)` 要求可复算的 evidence digest；`run-and-evaluate` 负责真实运行命令并生成这些证据。
- Python `bool` 不能作为退出码。真实 `returncode`、timeout、evidence digest 与最终 Scope audit 不能由 caller claim 替代。
- 命令前后都按 Scope Session 绑定的 `git|filesystem` 模式重算 Scope。验证合法产生 Snapshot、生成代码、Lock metadata 或 formatter 变更时，重新分类最终 Diff 并继续；只有最终 `no_touch`、工作区外或无关修改阻断。
- 最终 workspace actual diff 是 Changed File 的事实源；caller claim mismatch 只保留诊断，不是完成否决。
- Scope Contract Hash 自然包含向后兼容的 `primary_output`、`in_scope`、
  `out_of_scope`、`constraints`、`assumptions` 和 `resolved_decisions`。修改非目标、
  Acceptance 与最终 workspace actual diff 会进入 Verification Context digest；
  获批扩围必须先更新既有 Scope Session，不能新建 Session 或只改执行合同。
- Acceptance 与命令/evidence mapping 可在执行后从实际命令生成。行为变更应尽量提供相关验证；文档、配置、图形和小型重命名不因缺少形式化 source/test pair 而失败。
- `expected_write_paths`/roots 是初始提示，不是 pre-write ACL；`no_touch` 与 workspace boundary 仍是硬边界。

文件：

- `verification-execution-contract.schema.json`：planned argv 与 oracle 输入合同。
- `verification-execution-contract-template.json`：生产入口模板。
- `verification-evidence.schema.json`：runner 生成的 evidence 数据合同。
- `verification-evidence-template.json`：空的持久化结果模板。
- `verification-result-receipt.schema.json`：Managed Workflow 中 Verification Gate 结果收据的唯一字段合同。
