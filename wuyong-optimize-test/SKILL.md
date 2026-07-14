---
name: wuyong-optimize-test
description: Test Co-change Gate：固定使用 <IMPLEMENTATION_ROOT>/test，映射行为改动与测试变更，并以真实验证或用户 waiver 收口。
---

# wuyong-optimize-test

`wuyong-optimize-test` 是可显式调用、也可由 `wuyong-task-wizard` 在可写 slice 与 publish package 中按需加载的 Test Co-change Gate。它不是公开菜单项，不接管任务 lifecycle。

## 触发与不触发

触发：

- 用户要求补测试、优化测试或建立测试共变更机制；
- bugfix、small-task、vertical slice 或 publish package 修改行为代码；
- 行为 diff 没有对应新增/更新测试；
- bug 需要 regression case，或 auth/security/parser/migration 需要 negative case。

docs-only、纯只读分析与无行为变化可标记 `not-applicable`。缺 `IMPLEMENTATION_ROOT`、allowed writes 或验证边界时返回 `blocked`。用户明确 waiver 时必须保留 `waived_by_user`，不得声称 fully verified。

## 固定测试根合同

当前工程 canonical 测试根固定为：

```text
<IMPLEMENTATION_ROOT>/test
```

- 已有 `test/` 就复用，不覆盖、不迁移。
- 缺失时只可在已授权工程根内非破坏性创建 `test/README.md`、`test/test-manifest.json` 与常规子目录。
- `tests/`、`src/test/` 或框架原生目录不替代 canonical test root，也不会单独满足共变更。
- 路径逃逸、绝对测试路径或指向工程外的 mapping 必须 block/fail。

## Framework Adapter 边界

当 runner 有原生测试位置时，只有经项目配置、runner 配置或用户确认得到的 `confirmed_native_location` 才可建立 adapter。adapter 负责 runner discoverability / command mapping，不取消 `<IMPLEMENTATION_ROOT>/test` 的 manifest、source-test mapping 与 evidence ownership。

仅扫描猜到的 `detected-only` 位置不能 pass；应记录 `runner_gap`、建议 adapter，并保持 `conditional-pending|unverified`。没有真实 runner 输出时不得伪造 pass。

## Test Oracle 与共变更流程

1. 从 Slice Contract 取得 root、allowed files、no-touch、acceptance criteria 与 required negative/regression cases。
2. 先形成 Test Oracle Contract，再实现行为改动。
3. 将 changed files 分类为 `behavior|not-applicable|needs_classification`。
4. 每个 behavior source 映射到至少一个本次新增或更新的 `test/**` 文件。
5. bugfix 要求 `regression|regression-negative`；security/auth/parser/migration/permission/validation 优先要求 negative case。
6. 运行真实验证命令；raw output 写 `ARTIFACT_ROOT`。
7. 用 manifest 记录 command、result、source/test mapping 与 artifact link。
8. 交给 Verification Gate；`completion_authority: Verification Gate`。

`--test-mapping-json` 只描述关系，不能凭空制造测试更新。未确认的 stem heuristic 最多是 `conditional-pending`。mapping 的 test files 必须是 actual test updates 子集，并覆盖全部 behavior source。

## CLI

```bash
python3 wuyong-optimize-test/scripts/optimize_test.py init --implementation-root <path> --project-slug <slug> --format json
python3 wuyong-optimize-test/scripts/optimize_test.py plan --implementation-root <path> --changed-files-json '["src/foo.py"]' --slice-contract <slice.json> --format json
python3 wuyong-optimize-test/scripts/optimize_test.py check --implementation-root <path> --changed-files-json '["src/foo.py","test/unit/foo_test.py"]' --test-mapping-json '[{"source_file":"src/foo.py","test_files":["test/unit/foo_test.py"],"case_type":"regression"}]' --slice-type bugfix --strict --format json
python3 wuyong-optimize-test/scripts/optimize_test.py record --implementation-root <path> --case-id regression-001 --source-files src/foo.py --test-files test/unit/foo_test.py --command "pytest test/unit/foo_test.py" --result pass --evidence codex_artifact/.../test-output.txt --require-test-file-exists --require-evidence-file-exists --format json
```

Windows 可用 `py -3`。recorded pass 必须有命令、真实 `test/**` 文件与 `codex_artifact` evidence。waiver 记录必须同时提供 waived scope、reason 与用户确认。

## 状态

- `cochange_present`：映射齐全，但仍待真实验证；不是 pass。
- `needs_verification`：需要执行并记录验证命令。
- `conditional-pending|partial`：存在分类、adapter 或测试缺口。
- `blocked`：root、path、manifest、policy 或 mapping 不合法。
- `unverified`：没有真实验证 evidence。
- `waived_by_user`：用户接受明确缺口，`fully_verified=false`。
- `pass`：只作为已记录 case result；整体完成仍由 Verification Gate 判定。

## 按需读取与验证

详细规则只在对应阶段读取：

- `references/project-test-root-contract.md`
- `references/framework-adapter-policy.md`
- `references/test-cochange-policy.md`
- `references/test-delta-contract.md`
- `references/completion-status-policy.md`

版本历史与架构叙事统一见 `../README.md` 与 `../WUYONG_SKILL_CLUSTER.md`。

```bash
python3 scripts/run_optimize_test_gate_selftest.py
python3 wuyong-optimize-test/scripts/run_case_matrix.py
python3 scripts/run_test_oracle_contract_selftest.py
```

禁止自动 commit/push/PR、迁移或删除历史测试、把 raw evidence 写入 Markdown、用 role-play/checklist/cache 代替真实测试。
