# CI Adapter Prompt Pack

## Purpose

识别项目 CI、测试、lint、typecheck、build 命令，把 CI 失败映射为 recovery task 和 verification evidence。

## Use When

- Verification Gate 需要发现能够证明 Acceptance 的项目原生命令。
- healthcheck 或 playdown final gate 需要验证计划。
- CI 或本地命令失败需要分类。

## Variables

- `IMPLEMENTATION_ROOT`: {{IMPLEMENTATION_ROOT}}
- `KNOWN_CI_FILES`: {{KNOWN_CI_FILES}}
- `PACKAGE_HINTS`: {{PACKAGE_HINTS}}
- `FAILURE_OUTPUT`: {{FAILURE_OUTPUT}}
- `ROUTE_PHASE`: {{ROUTE_PHASE}}

## Prompt

按需启用 `wuyong-ci-adapter`，输出 JSON：detected_ci、minimal_commands、full_commands、unavailable_commands、environment_blockers、ci_failure_mapping。

若命令不可用或依赖缺失，标记 environment_blockers 并按需启用 environment-doctor。CI 失败要映射为 recovery task proposal，不得把失败吞掉或声称 completed。
