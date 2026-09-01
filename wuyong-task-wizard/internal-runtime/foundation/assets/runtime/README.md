# Project-local internal runtime foundation

This directory contains deterministic runtime foundation code copied from Wizard's private `internal-runtime/foundation` package.

Allowed content: runtime code, schemas, templates, README, VERSION, runtime.policy.json, context-safe manifest and selftest fixtures.

Raw evidence, worker results, verifier results, logs, validation output and large JSON dumps must be written under `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/`.

Public CLI adapters use `bounded_subprocess.run_bounded_streams` for separately bounded stdout/stderr, immediate over-limit termination, finite timeout, owned process-tree cleanup and digest/count/termination evidence. Windows attaches a kill-on-close Job before the child resumes; POSIX cleanup applies to descendants that remain in the owned process group. Callers must return only a small cleaned diagnostic summary to model context.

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

`foundationctl.py` delegates non-verification commands to `foundationctl_core.py`. Verification implementation and workspace scope facts are colocated in `verification_runtime.py`, `verification_gate_runtime.py`, `verification_gate_core.py`, `scope_guard.py`, `git_scope.py`, and `trusted_command_runner.py`; no source-repository-relative import is allowed after deployment. Verification audits the Scope Session before commands and rereads the bound workspace afterward. The final Git or filesystem diff is authoritative: legitimate formatter, generator, lock-file, or snapshot changes are reclassified into the final scope and reported instead of failing merely because the pre/post diff hash changed. Read-only verification remains compatible when no Changed Files and no task diff fingerprint exist.

Scope 边界补充：任务开始时的真实工作树是 authoritative baseline。Dirty File 只记录为
`preexisting_dirty_files` 和 baseline state，用于区分任务前修改、保护其不被 reset/restore
以及最终报告；它没有 waiver、receipt 或人工授权权力。`expected_write_paths` 与
`expected_write_roots` 只是初始预期，最终由真实 Git 或 filesystem diff、任务因果映射、工作区边界和
`no_touch` 决定范围是否合理。
