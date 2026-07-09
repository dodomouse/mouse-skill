# Bugfix Principles

- Think Before Coding
- Simplicity First
- Surgical Changes
- Goal-Driven Execution

## Wuyong Interpretation

- Think before fixing: 先列明 bug、假设、缺失信息和 success criteria。
- Simplicity first: 优先 reproduce、minimal failure、最小测试、最小修改。
- Surgical changes: 每一行 diff 都必须追溯到 bug，不做 drive-by refactor。
- Goal-driven verification: 修复前定义验收，修复后用 regression 和 evidence 证明。
