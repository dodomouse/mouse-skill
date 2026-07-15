# Wuyong 外部方法 Provider 审计

审计日期：2026-07-14
范围：Superpowers、CLI-Anything、Ralph Loop
采用类型：external-install-only + local-original-adapter；no-vendor

## 结论

三个上游都保留在仓库外。mouse-skill 只维护身份、固定审计来源、检测/缺失补装策略和本地原创治理 adapter，不复制第三方源码、skill tree、installer、hook、prompt pack、plugin metadata 或二进制。

- Superpowers 是通用工程方法 provider；Wuyong 保留 Policy、Path、Test Oracle、Runtime Observation、Evidence、Verification 与 Publish Package Gate。
- CLI-Anything 是按需调试 provider；安装完成不等于目标 CLI 可运行，仍需 explicit target handshake 与 quarantine/ready 判定。
- Ralph Loop 当前只提供 canonical identity 与 compatibility evidence；Wuyong runtime 是 Codex 自动恢复的 execution authority。

用户已明确授权：运行 mouse-skill 安装器时，自动检测并补装缺失的三项 provider。该授权不包含升级、降级、覆盖已有安装，也不扩大运行期网络、Git、凭据、生产或发布权限。

## Source Cards

### Superpowers

- 官方仓库：<https://github.com/obra/superpowers>
- 官方 Codex plugin 文档：<https://developers.openai.com/codex/plugins>
- canonical plugin：`superpowers@openai-curated`
- 按 install kind 分离的版本：官方 marketplace plugin `5.1.3`；legacy official copy/clone `6.1.1`，固定 Git commit `d884ae04edebef577e82ff7c4e143debd0bbec99`（2026-07-14 `ls-remote HEAD` 与 v6.1.1 tag 指向均核对）。
- 最低 identity evidence：官方 marketplace 的 `source.path` 必须精确落在当前 `$CODEX_HOME/.tmp/plugins/plugins/superpowers`，`.codex-plugin/plugin.json` 必须匹配 5.1.3 身份字段，并逐一重哈希 plugin catalog 的 11 个方法 skill；legacy 路径则必须同时满足官方 remote、v6.1.1 exact commit、clean worktree、legacy catalog 全量 11-skill 审计锚点和固定位置 observation receipt。available-only marketplace cache 只记为 `marketplace-available`，不等于 installed；不得把 commit 对应的 6.1.1 误报为 5.1.3。
- 采用：brainstorming、writing plans、plan execution、TDD、systematic debugging、review、verification、branch finishing、skill authoring。
- 拒绝：让 provider 取代 Wuyong governance/completion authority；把目录存在写成真实调用；自动升级已有安装。

### CLI-Anything

- 官方仓库：<https://github.com/HKUDS/CLI-Anything>
- 官方 Hub：<https://clianything.cc/>
- 审计 tag：`v0.4.0`
- 审计 commit：`dc7392489222dbcc520817609290755d6dd8b0bb`
- Codex 安装入口：上游 `codex-skill/scripts/install.ps1|install.sh`
- installer 审计锚点：`install.ps1=46dd3b37d46fa1705bd230ff9b9bedf49103667a88b92e49856f020a7dff2598`；`install.sh=d66b6928276a5f75a6adb27e6c6a4610eaf6048fe106c6bffafadb6adc951b62`。执行前必须再次确认 exact commit、clean worktree、无路径间接层和 installer SHA256；Windows 在最后复验到 installer 返回期间持有 checkout 文件/目录 deny-write/delete handle。
- 最低 identity evidence：目标 skill root 同时包含 canonical frontmatter `name: cli-anything`、`SKILL.md`、`references/HARNESS.md` 与 commit-bound provider receipt；bootstrap verified observation 输出该 receipt 的真实路径与现场 SHA256，handshake 不接受 target 自报 receipt identity。
- 采用：GUI/服务/源码系统的 CLI harness 方法、目标 handshake、严格 `ToolCapability`、结构化 argv 调试、版本化 JSON output schema 和 postcondition evidence。
- 自治机械范围：目标 contract、Win32 pinning、正常/timeout 共用的进程树清理和审计算法均已实现，但当前仓库没有可达的 production kernel-sandbox backend，因此总体状态是 `host_capability_required`，不能声称 CLI 自主调试已经可用。Windows containment 使用受信 stdin wrapper + kill-on-close Job Object；POSIX 使用 process group，不能阻止恶意 `setsid()`，故不能替代 sandbox。默认 `run_audit()` 在创建 artifact 或执行 target 前 fail closed。测试注入路径额外要求 host-pinned verifier identity；verifier 读取 runner 写入的受控 observations JSON，校验三项正向命令的 strict JSON/returncode、拒绝型 negative probe 与 observation file/digest，任意 distinct echo wrapper 不能替换 trust anchor。只有未来宿主提供真实 kernel sandbox 且上述证据、implementation tree snapshot、Policy capability receipt SHA256 全部通过时，才可进入 ready。`scoped-write` 与 `non-idempotent` 始终不得开放。
- 拒绝：vendor 上游源码/installer；把旧 `npx skills add` 当当前 Codex canonical 入口；运行时临时生成或安装 CLI；未经 Path/Policy/Observation Gate 运行任意命令；把无效、未知字段或版本不匹配的 CLI 输出升级为 verification candidate。

### Ralph Loop

- 官方 PyPI：<https://pypi.org/project/ralph-loop/>
- 官方仓库：<https://github.com/iwebercodes/ralph>
- canonical distribution：`ralph-loop`
- console entry point：`ralph`
- 审计版本：`0.6.0`
- wheel SHA256：`b9e40c4b70e47e7ede8832f33f8c5962db5293a898ef7ca4d91b588ef4ea2a49`
- identity evidence：`check` / `plan` 只读取 pipx / Python metadata 与 bounded entry-point 路径，不执行 provider code；`ensure` 才对已有安装运行真实 `--version` / import smoke。自动补装须绑定 10 个 audited wheel SHA256、隔离 venv receipt、import smoke 与 executable digest。PATH 同名命令不足以证明。
- 采用：安装身份、版本状态、loop provider compatibility evidence。
- 拒绝：把当前主要面向 Claude Code 的 `ralph run` 自动接管 Codex；让 Ralph stop signal 取代 Verification Gate；把 `JH427/ralph-codex` 当同一 identity。

## Adoption Matrix

| 上游能力 | 决策 | 本地落点 | 保留边界 |
| --- | --- | --- | --- |
| Superpowers 通用工程方法 | extend-existing-skill | `wuyong-external-capability-adapter` + `wuyong_method_route_bridge.py` | `MethodInvocation` 只记录选择；Wuyong envelope 不丢失 |
| Wuyong 重复 bugfix/TDD/debug/review 流程 | compress-to-bridge | 五个内部 compatibility module | provider missing/incompatible 时可 lossless fallback |
| CLI-Anything 安装 | external-install-only | `external_dependency_bootstrap.py` | 固定 tag/commit、clean worktree、installer content anchor、Windows checkout handle pin、仓库外 clone、安装后复验 |
| CLI-Anything 调试执行 | local-original-adapter / host-capability-required | `wuyong-task-wizard/scripts/cli_provider_adapter.py` | production kernel sandbox 尚未接入，默认 quarantine；测试 contract 覆盖 host-pinned verifier、受控 observations、strict JSON、整树 timeout 与 pre-exec/pre-ingest recheck |
| Ralph 循环执行 | reject-as-backend | `autonomous_loop.py` 的 provider role 字段 | Wuyong runtime 掌权；Ralph compatibility-only |
| 有界自动恢复 | extend-existing-runtime / host-capability-required | `autonomous_dispatcher.py` + `autonomous_loop.py` + `autonomous_workflow_bridge.py` | 状态机上限 10、熔断、unknown reconciliation 已实现；bundled producer 缺少受信 token/cost telemetry，behavior-write 缺少受信 workspace diff provider，不能声称端到端多轮生产执行可用 |

## 安装合同

manifest source of truth：`external-projects/wuyong-external-capabilities.json`。

1. `check` 只读检测 canonical identity、已安装版本与 equal/outdated/newer；不得写入。
2. `plan` 只生成内置白名单 argv；manifest 是数据，不是任意命令注册表。
3. `ensure` 只安装 `missing` provider；任何可验证的 present 安装都不升级、不降级、不覆盖。
4. `ensure` 先取得 provider/root 跨进程 advisory lease，并在持锁后重新 detect；租约覆盖 install、post-install detect、finalize/rollback。该租约只约束遵守同一合同的 Wuyong installer，不能把外部写者创建的 footprint 推定成本事务所有。
5. 安装后重新执行 identity verification；partial/missing/incompatible 均 fail closed。目录型 target 只有经过 atomic directory claim、随机 transaction nonce 与 `(device, inode)` identity 三重绑定后才可递归回滚；任一证据改变时保留现场并报告 `ownership-unproven-preserved`。CLI-Anything 上游 installer 只写事务私有 `CODEX_HOME`，验证 staged skill 后才认领正式 target。Codex plugin manager 未提供可归属本次 `add` 的 transaction identity，因此 add/post-detect 失败时不得自动 `plugin remove`。
6. `--skip-external-dependencies` 完整关闭检测/安装；`--offline-external-dependencies` 对缺失项 fail closed。
7. `--scope repo` 不写用户级 plugin、skill 或 Python tool。
8. 所有 subprocess 使用固定 argv、`shell=False`、timeout；禁止 force push、commit/push 和凭据读取。

## MethodInvocation 合同

| phase | Superpowers skill | Wuyong fallback |
| --- | --- | --- |
| brainstorming | `superpowers:brainstorming` | `wuyong-vertical-slice-planner` |
| planning | `superpowers:writing-plans` | `wuyong-vertical-slice-planner` |
| executing-plan | `superpowers:subagent-driven-development` | `wuyong-task-playdown` |
| tdd | `superpowers:test-driven-development` | `wuyong-tdd-slice` |
| debugging | `superpowers:systematic-debugging` | `wuyong-diagnose-loop` |
| requesting/receiving review | 对应 `superpowers:*review*` | `wuyong-codereview` |
| verification | `superpowers:verification-before-completion` | `wuyong-verification-orchestrator` |
| branch finishing | `superpowers:finishing-a-development-branch` | `wuyong-closeout-sync` |
| skill authoring | `superpowers:writing-skills` | `wuyong-skill-auditor` |

首选 mode 为 `external_primary`。provider 必须同时满足身份已验证、`version_status=audited-equal`、`installed_version` 与 manifest 中对应 `install_kind` 的 plugin release 或 pinned legacy commit 精确相等，并由当前 Codex host 的精确 skill catalog 证明可调用；caller 自报状态和 filesystem presence 都不能替代机械比对。任何未审计、较旧、较新、未知或版本/安装类型不匹配的 provider，以及宿主交接失败或 provider 不可用，均进入 Wuyong compatibility fallback。任何 provider 结果仍回到 Wuyong acceptance matrix 和 Verification Gate。

## Autonomous Recovery 合同

- execution model：`foreground-host-mediated`
- `automatic_execution=false`：状态机不直接运行命令；host 保持调度责任。
- `default_continue=true`：已授权 final goal 内的正常轮次与可恢复失败不逐步询问。
- 默认 `max_iterations=10`、`no_progress_limit=2`、`same_failure_limit=3`、`max_loop_depth=1`。
- `admitted` 是 contract/state-machine admission，不是 producer availability。当前 bundled producer 仅执行只读 canonical argv verification；token/cost 为 `unavailable`，behavior-write pre-exec block，所以端到端状态是 `host_capability_required`。
- signed test receipt 优先于 caller semantic fields；signed fail/timeout 不可升级为 success，Verification Gate 的单一 argv command、returncode、timed_out、status 与 receipt SHA 必须逐项一致。
- timeout/crash/connection loss 为 unknown outcome 时先核对副作用；非幂等未知结果转人工决策。
- commit/push/publish、credentials、production mutation、安全/Policy/Path block、扩路径/预算与业务判断不自动重试。
- maker/checker 通过仅形成 verification candidate；Verification Gate 是唯一完成权限。

## CLI 调试合同

`detect → audit challenge → host sandbox/verifier gate → execution-record validation → handshake → quarantine/ready → run → postcondition → Verification Gate`。当前流程停在 host sandbox/verifier gate：仓库不提供生产 kernel sandbox，因而默认不会执行 target，也不会生成 ready receipt。单测专用注入 seam 只验证审计算法：目标 self-check/native E2E/read/negative probe 都在整树 timeout 下运行；受信 verifier 的 exact argv 与文件摘要由宿主固定，并消费 audit root 下的 immutable observations 文件，而不是回显调用方声明。runner 在 verifier 后再次比对 implementation tree snapshot，外造或改写 execution record 仍不能进入 handshake。未来生产 backend 还须保持结构化 argv、`shell=False`、canonical provider receipt 重哈希、精确 Policy capability/receipt SHA、cwd/allowed path boundary、环境 allowlist、private temp、ARTIFACT_ROOT raw output 与 pre-exec/pre-ingest recheck。exit 0 不等于系统正确；timeout 标记 `unknown_outcome` 且禁止自动 replay。

## 风险与回滚

- 外部 bootstrap：用 `--skip-external-dependencies` 回滚安装链；已装第三方不会被自动删除。
- Superpowers：adapter 回退 Wuyong thin bridge；不需要移除 provider。
- autonomous recovery：route 不满足 admission 或设置 loop policy off 时禁用；explicit Loop facade 保持兼容。
- CLI adapter：provider/target quarantine 即停止，不影响普通 Runtime Observation 路由。
- no-vendor：若发现第三方源码进入仓库，视为 release blocker 并移除该副本，保留 metadata/audit only。

## 验证入口

```text
py -3 test/test_external_dependency_bootstrap.py
py -3 test/test_external_method_adapter.py
py -3 test/test_superpowers_bridge_contract.py
py -3 test/test_superpowers_route_contract.py
py -3 test/test_autonomous_loop_runtime.py
py -3 test/test_autonomous_workflow_bridge.py
py -3 test/test_cli_provider_adapter.py
```

计划、未执行 checklist、目录存在、同名命令、worker 自评、loop stop 或 CLI exit 0 均不能单独作为完成 evidence。
