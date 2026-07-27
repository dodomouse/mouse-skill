# Project-local wuyong-runtime-foundation

This directory contains deterministic runtime foundation code copied from the repo-managed `wuyong-runtime-foundation` internal module.

Allowed content: runtime code, schemas, templates, README, VERSION, runtime.policy.json, context-safe manifest and selftest fixtures.

Raw evidence, worker results, verifier results, logs, validation output and large JSON dumps must be written under `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/`.

Verification has one production entry:

```bash
python foundationctl.py verification run-and-evaluate \
  --contract verification.json \
  --repository-root <repository> \
  --cwd <repository>
```

`--repository-root` is mandatory and is supplied by the trusted host, not by the
execution contract. The resolved `--cwd` must remain inside it. Before execution,
the host applies a deterministic repository-verification policy: shells,
interpreter inline evaluation, Git writes, publish/deploy/package mutation,
destructive commands, credential tools, production tools and system
configuration tools are blocked. Tool families use explicit verification
subcommand profiles; meta-execution such as `npm exec`, `npx`, `cargo run` and
`dotnet run` is blocked. Python is bound to the current trusted host interpreter;
other tools are PATH-resolved once and repository-local executable shadowing is
rejected. The canonical repository identity is included in the live capability
context. A contract describes acceptance and planned verification only; it does
not grant permission to cross those boundaries.

This argv policy is not an operating-system sandbox. Repository-owned test and
build definitions are executable code, and the trusted host environment and
PATH remain part of the trust boundary. The runner removes credential-like and
Git override environment variables, but callers must not describe the policy as
proof that arbitrary repository code has no side effects.

Without `--evidence-root` it uses and cleans a system temporary directory after the same-process Gate decision. Persistent evidence requires both `--artifact-root <ARTIFACT_ROOT>` and an `--evidence-root` located inside that root. Both must resolve under `<repository_root>/codex_artifact`; the contract cannot authorize an external evidence location. Command timeout is finite and capped at 3600 seconds.

`foundationctl.py` delegates non-verification commands to `foundationctl_core.py`. Verification implementation and Git scope facts are colocated in `verification_runtime.py`, `verification_gate_runtime.py`, `verification_gate_core.py`, `scope_guard.py`, `git_scope.py`, and `trusted_command_runner.py`; no source-repository-relative import is allowed after deployment. Verification audits the Scope Session before commands and rereads Git afterward. Write tasks compare the stable `actual_diff.task_diff_sha256` on both sides and fail closed when either fingerprint is absent, so formatter, generator, lock-file, snapshot, and same-file mutation side effects cannot pass unnoticed. Read-only verification remains compatible when no Changed Files and no task diff fingerprint exist. Material expansion paths and receipts are accepted only from the live Scope Session audit, never from preloaded execution-contract fields. The opaque capability context binds the session, contract, task diff, actual/claimed files, path constraints, dirty authorization, expansion receipts, Scope Map, and Change Budget.

Scope 边界补充：`expected_write_roots` 是显式递归初始授权和持续监控根，但始终服从
`no_touch`；具体 initial `expected_write_paths` 和递归根内后代不会仅因位于业务 module
roots 外而消耗 unexpected module budget。`authorize-dirty-waiver` 只能在用户接受
Dirty File 当前完整内容后，由既有 Session 签发绑定 baseline/current fingerprint 的
receipt；receipt 中 `task_diff_sha256` 只保留签发 provenance。被 waiver 文件内容变化
会使其失效，其他文件变化仍由各自 Scope Map 和全局 task Diff 审计。Verification 只接受
live audit receipts，拒绝 caller 预载或拼装。该 waiver 必须报告 `waived_by_user`，不得
声称原 Patch 已保留或 Verification `pass`。
