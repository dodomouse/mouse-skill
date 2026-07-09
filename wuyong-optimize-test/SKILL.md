---
name: wuyong-optimize-test
description: 测试共变更 Gate：显式优化/补测试，或在 wizard 写代码与 publish gate 中检查行为代码测试映射。
---

# wuyong-optimize-test

`wuyong-optimize-test` 固定代码改动必须测试共变更的执行纪律。它不是新的 task-wizard 菜单项；它是可显式调用、也可由 `wuyong-task-wizard` 在可写 slice 和 publish gate 中按需挂载的 Test Co-change Gate。

## 触发条件

- 用户显式调用 `$wuyong-optimize-test`、`使用 wuyong-optimize-test`、`补测试`、`优化测试`、`建立测试共变更机制`。
- `wuyong-task-wizard` 的 `bugfix`、`small-task` 或正式 `vertical-slice` 需要写行为代码。
- `publish.push` / commit package 包含行为代码改动，需要发布前测试共变更检查。
- 发现行为代码 diff 没有对应新增或更新测试。
- 用户要求整理测试用例、提升测试覆盖或把 bug 报告转成 regression case。

## 不触发条件

- 纯只读 code-analysis。
- docs-only 变更。
- 用户只要求解释测试理论。
- 当前 slice 没有 `IMPLEMENTATION_ROOT`、`allowed_files` / `allowed_writes` 或验证边界。
- 用户明确 waiver；必须记录 waived scope，最终不能写成 fully verified。

## 核心约束

- 当前工程测试根目录固定为 `<IMPLEMENTATION_ROOT>/test`。
- 已有 `test/` 时复用，不覆盖、不迁移。
- 没有 `test/` 时，只能非破坏性创建 `test/`、`README.md`、`test-manifest.json` 和常规子目录。
- 每个行为相关代码改动必须映射到至少一个新增或更新的测试用例。
- bugfix 必须有 regression case。
- security / auth / parser / migration 变更必须优先包含 negative case；没有对应测试时不能 `done`。
- 测试验证 public behavior，不测试私有实现细节。
- raw test output 写 `ARTIFACT_ROOT`；Markdown 只写摘要、manifest 和 artifact links。
- 没有测试证据不能声明 `done` / `verified` / `pass`。

## 标准流程

1. Resolve project root：从 wizard 的 Root Layout Detection / Slice Contract 取得 `IMPLEMENTATION_ROOT`；无法确定则 `blocked`。
2. Init test root：运行 `scripts/optimize_test.py init` 创建或复用 `<IMPLEMENTATION_ROOT>/test`。
3. Classify delta：把 changed files 分为 `behavior`、`not-applicable`、`needs_classification`。
4. Plan tests：行为改动生成 `test-change-contract.json`，bugfix 默认要求 regression case。
5. Check co-change：运行 `check`，没有测试、测试不在 `test/`、source 到 test 映射缺失或需要人工分类时，不能 pass。
6. Record evidence：验证命令运行后，用 `record` 写入 `test/test-manifest.json`，raw output 只登记 artifact link。
7. Verification Gate：最终状态必须由真实验证命令或等价验收证据支撑。

## CLI

```bash
python3 wuyong-optimize-test/scripts/optimize_test.py init --implementation-root <path> --project-slug <slug> --format json
python3 wuyong-optimize-test/scripts/optimize_test.py plan --implementation-root <path> --changed-files-json '["src/foo.py"]' --slice-contract <slice.json> --format json
python3 wuyong-optimize-test/scripts/optimize_test.py check --implementation-root <path> --changed-files-json '["src/foo.py"]' --test-files-json '["test/unit/foo_test.py"]' --format json
python3 wuyong-optimize-test/scripts/optimize_test.py check --implementation-root <path> --changed-files-json '["src/foo.py","test/unit/foo_test.py"]' --test-mapping-json '[{"source_file":"src/foo.py","test_files":["test/unit/foo_test.py"],"case_type":"regression"}]' --slice-type bugfix --strict --format json
python3 wuyong-optimize-test/scripts/optimize_test.py record --implementation-root <path> --case-id regression-001 --source-files src/foo.py --test-files test/unit/foo_test.py --command "pytest test/unit/foo_test.py" --result pass --evidence codex_artifact/.../test-output.txt --require-test-file-exists --require-evidence-file-exists --format json
python3 wuyong-optimize-test/scripts/optimize_test.py record --implementation-root <path> --case-id waived-001 --source-files src/foo.py --test-files test/unit/foo_test.py --command "" --result waived_by_user --waived-scope src/foo.py --waiver-reason "user accepted this test gap" --user-waiver-confirmed --format json
```

Windows 可用 `py -3` 替代 `python3`。

`init` 默认要求 `IMPLEMENTATION_ROOT` 已存在、是目录且包含项目标记；只有显式传 `--allow-create-root` 时才允许创建不存在的 root。

## 状态判定

- `pass`：只能作为 recorded case 的 `case_result` 出现；行为代码改动有 `test/` 下的实际测试更新，并有验证命令和 `codex_artifact` evidence。
- `recorded`：`record` 已写入或替换 manifest case；实际结果看 `case_result`，可能是 `pass` / `fail` / `partial` / `blocked` / `unverified` / `waived_by_user`。
- `cochange_present`：每个行为代码改动都映射到至少一个 `test/` 下测试更新，但还没有最终验证 evidence；这不是 `pass`。
- `needs_verification`：`check` 中的验证阶段字段，表示共变更存在但仍需运行验证命令并记录 artifact evidence。
- `not-applicable`：docs-only / image / artifact-only 变更。
- `conditional-pending`：存在需要人工分类的配置或 lock 文件，但已有测试更新可继续 gate。
- `partial`：配置、migration、lock 等需要人工分类且没有测试。
- `blocked`：缺少或误传 `IMPLEMENTATION_ROOT`、project marker 不满足、manifest 无法解析、路径边界不满足或写入测试根失败。
- `unverified`：测试已计划或记录不完整，但没有真实验证命令 evidence。
- `waived_by_user`：用户明确放弃测试；必须记录 waived scope，不能声称 fully verified。

`check` 可接收 full diff：`--changed-files-json` 中的 `test/**` 会自动归入实际测试更新；`tests/**` 和 `src/test/**` 只会标记为 legacy test，不满足项目级 `test/` 共变更要求。`actual_test_updates` 只能来自 `--test-files-json` 或 full diff 中的 `test/**`。`--test-mapping-json` 只表达 source 到 test 的关系，不能凭空制造测试更新；显式 mapping 必须覆盖所有 behavior source，且 mapping 中的 `test_files` 必须是实际测试更新的子集，否则返回 `fail` / `missing_source_test_mapping` 或 `mapped_test_not_in_actual_test_updates`。未传显式 mapping 时，stem heuristic 只能输出 `conditional-pending` / `heuristic_mapping_requires_confirmation`，不能直接输出 `cochange_present`。`--require-test-file-exists` 会要求实际测试文件已存在于 `<IMPLEMENTATION_ROOT>/test` 下；`--strict` 自动启用该检查，且 `conditional-pending` 返回非 0，供外层强 gate 使用。

`--slice-type bugfix` 或 `--require-regression-case` 会要求行为改动至少有一个 `case_type=regression` 或 `case_type=regression-negative` 的 mapping。`auth` / `security` / `parser` / `migration` / `permission` / `validation` 等路径 segment 改动要求 mapping 中体现 negative case 信号，例如 `negative`、`invalid`、`unauthorized`、`forbidden`、`malformed` 或 `regression-negative`；缺失时最多 `conditional-pending` / `missing_negative_case`。negative case 只允许从 `case_type`、`acceptance`、`verification_command` 和 `test_files` 文件名判断，不允许用 `evidence` 路径满足。

`record --result pass` 必须有验证命令和 `codex_artifact` evidence；传 `--require-test-file-exists` 时 test files 必须指向 `<IMPLEMENTATION_ROOT>/test` 下真实文件，传 `--require-evidence-file-exists` 时 evidence 还必须指向本地真实文件。`record --result waived_by_user` 必须同时提供 `--waived-scope`、`--waiver-reason` 和 `--user-waiver-confirmed`，记录中会保留 `fully_verified=false`。

## 反合理化规则

| 常见跳步理由 | 必须遵守的现实约束 |
| --- | --- |
| “只是小改动，不用补测试” | 只要改动影响行为，就需要测试共变更或明确 waiver。 |
| “现有测试应该覆盖” | 必须说明具体测试文件和验证命令；否则最多 `unverified`。 |
| “先改代码，最后补测试” | wizard 可写 slice 应先形成 test-change contract；bugfix 必须有 regression case。 |
| “runner 不识别 test/” | 记录 runner gap 和适配建议，不能伪造 pass。 |

## 红旗

- 行为代码改动没有 `test/` 下测试文件。
- 测试写在 `tests/`、`src/test/` 等历史目录但没有 manifest 兼容登记。
- `package.json`、Dockerfile、migration、lock file 未分类却写 pass。
- raw test output 粘贴到 Markdown context。
- 用同会话 checklist、角色扮演 reviewer 或未运行命令代替测试 evidence。

## 按需读取

- `references/project-test-root-contract.md`：需要初始化或审查 `<IMPLEMENTATION_ROOT>/test` 时读取。
- `references/test-cochange-policy.md`：需要判断行为改动是否必须补测试时读取。
- `references/test-delta-contract.md`：需要生成或审查 `test-change-contract.json` 时读取。
- `references/framework-adapter-policy.md`：runner 不能识别 `test/` 或需要适配命令时读取。
- `references/completion-status-policy.md`：需要给出 pass / partial / blocked / unverified / waived_by_user 判定时读取。
- `templates/`：需要生成 manifest、case、gap report 或 co-change report 时读取。
- `scripts/optimize_test.py`：需要 deterministic init / plan / check / record 时运行。

## 验证证据

最低验证：

```bash
python3 -m py_compile wuyong-optimize-test/scripts/optimize_test.py
python3 scripts/run_optimize_test_gate_selftest.py
python3 wuyong-optimize-test/scripts/run_case_matrix.py
py -3 wuyong-optimize-test/scripts/optimize_test.py --help
.\wuyong-optimize-test\scripts\self-test.ps1
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skills.py
python3 scripts/validate_skill_capabilities.py
python3 scripts/sync_skill_capabilities.py --check --skill wuyong-optimize-test
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_trigger_eval_selftest.py
python3 scripts/run_routing_consistency_selftest.py
```

可作为 evidence 的只有命令输出、manifest diff、验证命令结果、artifact links、Verification Gate 和 Change Impact Review。计划、未执行 checklist、未核验子 agent 结论、cache result 和 role-play 都不能作为完成证据。

## 禁止行为

- 不新增 task-wizard 公开菜单项。
- 不替代 `wuyong-tdd-slice`、`wuyong-testcase-normalizer` 或 `wuyong-verification-orchestrator`。
- 不自动生成大量测试并声称覆盖；必须可映射到具体行为改动。
- 不迁移或删除历史 `tests/` / `src/test/`。
- 不写 raw evidence 到 Markdown-only context。
- 不自动 commit、push、PR 或 force push。
