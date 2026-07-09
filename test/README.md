# Project Test Root

This directory is managed by the Test Co-change Gate.

## Repository Contracts

`test_repository_contracts.py` creates repository-wide structural contract
tests from tracked files and static symbols. It is intentionally standard
library only, so it can run before optional dependencies are installed.

The suite covers:

- tracked file existence
- UTF-8 text readability
- merge-conflict marker absence
- Python syntax compilation
- strict JSON parsing for non-template JSON files
- Bash syntax for tracked shell scripts
- static symbol index contracts for Python, shell, PowerShell, JS and TS files

Run:

```bash
python3 -m unittest discover -s test -p 'test_*.py'
```

The latest verified root run generated 11274 unittest cases.

The suite is a structural and contract layer. It does not claim full business
behavior coverage; existing skill selftests and root healthchecks remain the
behavior verification layer.

## Behavior Suites

`test_behavior_suites.py` wraps the repository's existing behavior selftests,
workflow-runtime selftest, install scope checks, cluster audit, route checks,
code-map checks, capability registry checks and quick root healthcheck as
`unittest` cases. It uses a child-process recursion guard so the root test
command can safely include the root quick healthcheck.

Run only the behavior layer:

```bash
python3 -m unittest discover -s test -p 'test_behavior_suites.py'
```
