# Verification Evidence

本目录保存 Wizard 的 Verification 执行合同与 evidence 数据合同，不定义独立认知方法或公开 Skill。

生产入口：

```bash
python foundationctl.py verification run-and-evaluate \
  --contract verification.json \
  --repository-root <repository> \
  --cwd <repository>
```

`repository_root` 由可信宿主单独提供，不属于 execution contract 的授权字段；canonical root 会绑定到同进程 opaque capability。入口只允许显式的仓库验证命令 profile，拒绝 shell、inline eval、meta-execution、Git 写入、发布/生产/凭据/系统配置和破坏性命令。

该入口在同一受信任 Python 进程中严格校验 execution contract、执行 planned `argv`、采集完整输出、运行显式确定性 oracle、复验 evidence hash，并调用 Verification Gate。入口拒绝未知的顶层或 command 字段、`command` alias，以及调用方预填的 `command_results` 或 `evidence`。

所有 canonical Verification `pass` 都必须收到同进程 Host Router 签发的 opaque route-admission capability，并同时携带与其 `primary_route_id`、policy version/digest、matched trigger、normalization source 和 instruction digest 精确匹配的 `independent_review_requirement` 投影；投影省略或不一致均为 `unverified`。`independent_review_required=true` 只能把 Host 的 `false` 升级为 `true`，`false` 或省略不能证明低风险。纯 JSON CLI 没有 Host capability 注入面，因此低风险和高风险路径都保持 `unverified`，不得 `pass`。

当 effective requirement 为高风险时，canonical Gate 还必须收到由显式 `HostReviewRegistry`、已注册 `HostReviewVerifier`、非序列化 receipt 和真实 reviewer-owned Artifact 共同验证后签发的独立 Review capability；serialized review result、provenance 或 receipt 均不能自授权。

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

核心约束：

- 完成状态只能是 `pass | partial | blocked | unverified | waived_by_user`。
- `pass` 同时要求整数 `returncode=0`、完整 `output_captured=true`、`output_truncated=false` 和由 runner 计算的 `oracle_status=pass`。
- 只支持有界的 `output_contains` 与 `json_equals` oracle。`output_contains` 必须提供 required `all`，可提供 forbidden `none`，并通过 `ignore_case` 明确大小写规则。通用正则 oracle 被禁用，避免 ReDoS。
- 缺少、未知或配置无效的 oracle 只能阻断生产合同或得到 `unverified`。
- 输出超过 runner 上限时会保留截断诊断文件，但 `output_captured=false`，不得 `pass`。
- opaque capability 只存在于执行和 Gate 所在的同一进程；JSON、artifact、worker、cache、自评和跨进程恢复不能携带完成权限。
- 裸 `evaluate_verification_gate(payload)` 与根级 JSON Gate CLI 只能重新判定为 `unverified`，不能复用旧结果获得 `pass`。
- Python `bool` 不能作为退出码；waiver 必须记录范围、原因和 `authorized_by=user`。
  Dirty Patch waiver 还必须来自 `authorize-dirty-waiver` 的 Session receipt，并绑定
  `baseline_fingerprint` 和当前 `current_fingerprint`；receipt 中的
  `task_diff_sha256` 只保留签发时 provenance，当前完整任务 Diff 由 live audit 独立
  审计。它只表示用户接受当前完整内容，相关文件必须报告 `waived_by_user`；不得写成
  原 Patch 已保留或 Verification `pass`。
- 有写入时合同提供 `scope_session_id`、Scope Contract Hash、
  `claimed_changed_files` 与扩展后的 `change_scope_map`；调用者不得提供
  `actual_changed_files`。实际文件来自 Scope Session 的 Git Diff。Gate 对写任务要求
  32 位小写十六进制 Session ID、64 位小写 Scope Contract / task diff Hash，以及合法
  baseline HEAD；任一缺失或格式非法都 fail closed。
- execution contract 中的 `authorized_scope_expansions` 必须为空；授权路径、
  `scope_expansion_authorizations` 和 Dirty Patch waiver receipt 只能来自同一 Scope
  Session 的实时审计。Verification Gate 拒绝调用者预载、复制或拼装 receipt，并核对
  文件、Acceptance、用户授权引用与被 waiver 文件的当前内容指纹；缺失、陈旧或伪造
  receipt 均阻断。其他文件变化不使该 receipt 失效，仍由各自 Scope Map 和全局
  `task_diff_sha256` 审计。
- 命令执行前先调用部署 Runtime 中的 `scope_guard.py audit-diff`；范围失败时不运行
  验证命令。命令后重新审计并比较稳定的 `actual_diff.task_diff_sha256`，新增 Lock File、
  Snapshot、生成代码，或继续改写同一个已授权文件时均返回
  `verification_command_modified_scope`。写任务任一侧缺少合法 SHA-256 时 fail closed；
  没有 Changed Files 的只读验证兼容不提供该字段的 Runtime。
- opaque capability 的 Verification Context Hash 绑定 Scope Session、Scope Contract、
  baseline HEAD、`task_diff_sha256`、actual/claimed Changed Files、预期路径、`no_touch`、
  Dirty 授权、Dirty waiver receipt、扩权 receipt、Scope Map 与 Change Budget；修改
  其中任一项都不能复用 capability。Gate 只接受命令前、命令后 live audit 返回且仍与
  当前 Session 内容绑定的 receipt；caller-provided receipt 没有完成权限。
- Scope Contract Hash 自然包含向后兼容的 `primary_output`、`in_scope`、
  `out_of_scope`、`constraints`、`assumptions` 和 `resolved_decisions`。修改非目标、
  Acceptance 或已解决决定会改变 Hash，使旧 Verification Context capability 失效；
  获批扩围必须先更新既有 Scope Session，不能新建 Session 或只改执行合同。
- `actual_changed_files` 与 Claim 不一致返回 `changed_file_claim_mismatch`。未映射、
  目录级 `no_touch`、未授权 Dirty Patch、非法 reason/authorization source、未授权
  Material Expansion 或非 `in_scope` Guard 状态均不能返回 `pass`。
- `allowed_paths` 是访问边界，不是任务范围；允许一个目录不授权修改该目录任意文件。
- `expected_write_roots` 则是显式递归初始授权与监控根，但仍服从 `no_touch`、Acceptance
  映射和 live audit；它不能覆盖目录级禁止项。具体 initial `expected_write_paths` 和
  递归根内后代不会仅因位于业务 module roots 之外而消耗 unexpected module budget。

文件：

- `verification-execution-contract.schema.json`：planned argv 与 oracle 输入合同。
- `verification-execution-contract-template.json`：生产入口模板。
- `verification-evidence.schema.json`：runner 生成的 evidence 数据合同。
- `verification-evidence-template.json`：空的持久化结果模板。
