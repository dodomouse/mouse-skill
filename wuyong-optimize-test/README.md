# wuyong-optimize-test

`wuyong-optimize-test` 是测试共变更 Gate。它为当前工程建立 `<IMPLEMENTATION_ROOT>/test`，检查行为代码改动是否同步新增或更新测试，并把测试映射记录到 `test/test-manifest.json`。

最小验证：

```powershell
.\wuyong-optimize-test\scripts\self-test.ps1
py -3 wuyong-optimize-test/scripts/optimize_test.py --help
```

POSIX 环境：

```bash
bash wuyong-optimize-test/scripts/self-test.sh
python3 wuyong-optimize-test/scripts/optimize_test.py --help
```

脚本入口：

```bash
python3 wuyong-optimize-test/scripts/optimize_test.py init --implementation-root <path> --project-slug <slug> --format json
python3 wuyong-optimize-test/scripts/optimize_test.py plan --implementation-root <path> --changed-files-json '["src/foo.py"]' --format json
python3 wuyong-optimize-test/scripts/optimize_test.py check --implementation-root <path> --changed-files-json '["src/foo.py","test/unit/foo_test.py"]' --test-mapping-json '[{"source_file":"src/foo.py","test_files":["test/unit/foo_test.py"],"case_type":"regression"}]' --slice-type bugfix --strict --format json
python3 wuyong-optimize-test/scripts/optimize_test.py record --implementation-root <path> --case-id regression-001 --source-files src/foo.py --test-files test/unit/foo_test.py --command "pytest test/unit/foo_test.py" --result pass --evidence codex_artifact/.../test-output.txt --require-test-file-exists --require-evidence-file-exists --format json
```

`check` 可接收 full diff，会把 `test/**` 自动计入实际测试更新；`tests/**` / `src/test/**` 只作为 legacy test 标记，不能满足项目级 `test/` 共变更。显式 `--test-mapping-json` 必须覆盖所有 behavior source，mapping 中的测试文件也必须来自实际测试更新。`--strict` 会要求测试文件真实存在，bugfix 需要 regression mapping，auth / security / parser / migration / permission / validation 等路径 segment 需要 negative case 信号。negative case 只从 `case_type`、`acceptance`、`verification_command` 和测试文件名判断，不从 evidence 路径判断。

`check` 只给出共变更阶段判定，例如 `cochange_present` / `needs_verification`，不能当成最终 `pass`。`record` 成功时输出 `status=recorded` 和 `case_result`；只有 `case_result=pass` 同时带有验证命令、`codex_artifact` evidence，并在需要时通过 `--require-test-file-exists` / `--require-evidence-file-exists` 后，manifest 里的测试结果才可支撑最终验证声明。
