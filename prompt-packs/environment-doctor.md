# Environment Doctor Prompt Pack

## Purpose

诊断环境、依赖、runtime versions、sandbox differences 和 service startup，区分代码失败与环境阻塞。

## Use When

- ci-adapter 发现命令不可用。
- diagnose-loop 判断 ENV_BLOCKED。
- verification-orchestrator 需要区分代码失败和环境阻塞。

## Variables

- `IMPLEMENTATION_ROOT`: {{IMPLEMENTATION_ROOT}}
- `COMMAND_OR_SERVICE`: {{COMMAND_OR_SERVICE}}
- `FAILURE_SUMMARY`: {{FAILURE_SUMMARY}}
- `REQUIRED_RUNTIMES`: {{REQUIRED_RUNTIMES}}
- `SANDBOX_CONTEXT`: {{SANDBOX_CONTEXT}}

## Prompt

按需启用 `wuyong-environment-doctor`，输出 environment_status: ready / partial / blocked，以及 runtime_versions、missing_dependencies、missing_env_vars、service_startup、sandbox_differences、recommended_fix。

若状态不是 ready，verification-orchestrator 必须把完成判定降为 partial / blocked / unverified，并说明 blocker 类型。
