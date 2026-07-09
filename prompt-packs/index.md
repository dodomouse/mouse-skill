# Prompt Pack Index

Machine-readable index for `prompt-packs/*.md`.

```json
{
  "schema_version": 1,
  "prompt_packs": [
    {
      "name": "healthcheck",
      "path": "prompt-packs/healthcheck.md",
      "description": "模式化健康检查 prompt：覆盖快速检查、当前 CODEX_HOME 安装一致性、完整 deterministic 检查和临时安装烟测，并输出 Healthcheck Result Matrix。",
      "variables": []
    },
    {
      "name": "task-wizard",
      "path": "prompt-packs/task-wizard.md",
      "description": "统一公开入口，支持 `-w` 显式打开本地 Wizard 管理页 / Task Queue Gate；默认只显示健康检查、修 bug、分析代码、小任务、大任务、承接已有 Codex / 无上下文任务 6 项菜单，再用中文编号选项在当前对话内直接执行内部路由；agent-friendly scaffold 与 commit / push / PR / publish 只作为 explicit optional gate。",
      "variables": [
        "USER_REQUEST",
        "PROFILE_HINT",
        "KNOWN_PATHS",
        "KNOWN_MATERIALS"
      ]
    },
    {
      "name": "agent-friendly-project",
      "path": "prompt-packs/agent-friendly-project.md",
      "description": "task-wizard explicit optional gate 的项目启动 prompt pack；默认 plan-only，只有目标目录、写入授权、文件清单、allowed/no-touch 和 validation commands 确认后才 scaffold。",
      "variables": [
        "PROJECT_GOAL",
        "TARGET_DIR",
        "TARGET_STACK",
        "INCLUDE_CLAUDE_MD",
        "ALLOWED_PATHS",
        "NO_TOUCH_PATHS",
        "VALIDATION_COMMANDS",
        "CI_NEEDS",
        "START_MODE",
        "STOP_CONDITIONS"
      ]
    },
    {
      "name": "task-context",
      "path": "prompt-packs/task-context.md",
      "description": "wizard 内部全局任务编号和跨 Codex 上下文恢复 prompt pack，管理 task-record、run-record、resume-card、task-kb、lease、same-task command preflight 和 closeout footer。",
      "variables": [
        "TASK_CONTEXT_ACTION",
        "GLOBAL_TASK_NO",
        "TASK_CONTEXT_ROOT",
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "ALLOWED_PATHS",
        "NO_TOUCH_PATHS",
        "SAFETY_BOUNDARY",
        "ACTIVE_ROUTE_SKILLS",
        "CORRECTION_MEMORY_STATUS",
        "SELF_IMPROVING_PREFLIGHT"
      ]
    },
    {
      "name": "frontend-business-map",
      "path": "prompt-packs/frontend-business-map.md",
      "description": "wizard 内部前端代码分析 prompt pack，把前端源码、业务背景、测试用例和操作手册转换为 code-map 前端候选、控件业务语义表和点击路径模型。",
      "variables": [
        "PROJECT",
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "FRONTEND_STACK",
        "BUSINESS_DOMAIN",
        "BUSINESS_KEYWORDS",
        "ONLINE_RESEARCH_ALLOWED",
        "TESTCASE_PATHS",
        "MANUAL_PATHS",
        "OUTPUT_GOAL",
        "ALLOWED_PATHS",
        "NO_TOUCH_PATHS",
        "ACCEPTANCE"
      ]
    },
    {
      "name": "closeout-sync",
      "path": "prompt-packs/closeout-sync.md",
      "description": "内部/测试用收尾同步 prompt pack；在 task wizard 任意分支最终输出前只读检查 README、AGENTS.md、docs、CONTEXT_ROOT、ARTIFACT_ROOT 和 KNOWLEDGE_ROOT proposal。",
      "variables": [
        "PROJECT",
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "COMPLETED_WORK",
        "CHANGED_FILES",
        "EVIDENCE_MANIFEST",
        "SYNC_SCOPE"
      ]
    },
    {
      "name": "correction-memory",
      "path": "prompt-packs/correction-memory.md",
      "description": "wizard 内部纠错记忆 prompt pack；捕获用户纠错、召回相关 correction memory、生成 Avoidance Checklist，并在 closeout 中生成 promotion proposal。",
      "variables": [
        "PROJECT",
        "TASK_TYPE",
        "SKILL_ROUTE",
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "USER_CORRECTION",
        "CURRENT_TASK",
        "KNOWN_CORRECTIONS",
        "SELF_IMPROVING_MEMORY_ROOT"
      ]
    },
    {
      "name": "existing-context-readonly-audit",
      "path": "prompt-packs/existing-context-readonly-audit.md",
      "description": "只读审计已有 context，输出 inventory、do-not-duplicate 和 attachment plan。",
      "variables": [
        "CONTEXT_ROOT",
        "PROJECT_NAMESPACE",
        "AUDIT_GOAL"
      ]
    },
    {
      "name": "cluster-flow-dry-run",
      "path": "prompt-packs/cluster-flow-dry-run.md",
      "description": "运行 v0.4 synthetic cluster flow dry-run 和带 flow 的集群审计。",
      "variables": []
    },
    {
      "name": "playdown-plan-only",
      "path": "prompt-packs/playdown-plan-only.md",
      "description": "启动 playdown plan-only，只生成 task graph、task_index、TASK_PLAN 和 first worker prompt。",
      "variables": [
        "PROJECT",
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "BIG_TASK"
      ]
    },
    {
      "name": "playdown-supervisor",
      "path": "prompt-packs/playdown-supervisor.md",
      "description": "正式进入 playdown Supervisor 执行，维护 serial_state 单写者、gate、recovery 和 final summary。",
      "variables": [
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "PLAN_ROOT"
      ]
    },
    {
      "name": "playdown-worker-one-shot",
      "path": "prompt-packs/playdown-worker-one-shot.md",
      "description": "启动一个 one-shot Worker，只领取一个 task，写结果后停止。",
      "variables": [
        "WORKER_ID",
        "TASK_FILE",
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT"
      ]
    },
    {
      "name": "evidence-review",
      "path": "prompt-packs/evidence-review.md",
      "description": "审查证据是否足够，检查 pass、partial、blocked、unverified 和 artifact manifest 边界。",
      "variables": [
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "CLAIM_OR_TASK"
      ]
    },
    {
      "name": "knowledge-update-review",
      "path": "prompt-packs/knowledge-update-review.md",
      "description": "审查 knowledge update proposal 是否可写入长期知识库。",
      "variables": [
        "KNOWLEDGE_ROOT",
        "CONTEXT_ROOT",
        "PROPOSAL_FILE"
      ]
    },
    {
      "name": "skill-audit",
      "path": "prompt-packs/skill-audit.md",
      "description": "审计本地 skill 集群或外部 skill，运行版本、结构、flow 和 self-test 验证。",
      "variables": []
    },
    {
      "name": "tdd-slice",
      "path": "prompt-packs/tdd-slice.md",
      "description": "对单个 vertical slice 执行 red-green-refactor，输出验证、证据和 handoff。",
      "variables": [
        "PROJECT",
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "SLICE_GOAL",
        "ACCEPTANCE"
      ]
    },
    {
      "name": "bugfix-discipline",
      "path": "prompt-packs/bugfix-discipline.md",
      "description": "约束 bugfix Worker 先确认 bug、复现、路径、允许修改范围和验收，再执行最小修复。",
      "variables": [
        "PROJECT",
        "BUG_SUMMARY",
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "KNOWN_REPRODUCTION",
        "ALLOWED_PATHS",
        "NO_TOUCH_PATHS",
        "ACCEPTANCE"
      ]
    },
    {
      "name": "diagnose-loop",
      "path": "prompt-packs/diagnose-loop.md",
      "description": "对失败执行复现、最小化、假设、观测、修复和回归诊断循环。",
      "variables": [
        "PROJECT",
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "FAILURE_SUMMARY"
      ]
    },
    {
      "name": "operation-guardrails",
      "path": "prompt-packs/operation-guardrails.md",
      "description": "执行 git/path/shell 操作前输出 allow、block 或 needs_user_decision 防护决策。",
      "variables": [
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "ACTION_OR_COMMAND",
        "ALLOWED_PATHS",
        "NO_TOUCH_PATHS"
      ]
    },
    {
      "name": "knowledge-distill",
      "path": "prompt-packs/knowledge-distill.md",
      "description": "从 run summary 和 evidence manifest 提炼稳定知识，生成 knowledge-update-proposal。",
      "variables": [
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "RUN_SUMMARY",
        "EVIDENCE_MANIFEST"
      ]
    },
    {
      "name": "execution-flow-dry-run",
      "path": "prompt-packs/execution-flow-dry-run.md",
      "description": "运行 v0.9 synthetic execution flow selftest，验证 execution skills 的 deterministic 文档链路。",
      "variables": []
    },
    {
      "name": "runtime-trace",
      "path": "prompt-packs/runtime-trace.md",
      "description": "内部 runtime trace prompt pack：为当前 run 生成不含 raw payload 的运行事实记录和 claim_evidence_map。",
      "variables": [
        "GLOBAL_TASK_NO",
        "RUN_ID",
        "TURN_ID",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "CLAIMS"
      ]
    },
    {
      "name": "policy-enforcer",
      "path": "prompt-packs/policy-enforcer.md",
      "description": "内部 policy gate prompt pack：写文件、shell、git、browser、tmux、knowledge/context write 或 lease takeover 前输出 Policy Decision。",
      "variables": [
        "ACTION",
        "SCOPE",
        "TASK_CONTEXT_ROOT",
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "ALLOWED_PATHS",
        "NO_TOUCH_PATHS",
        "RISK_SUMMARY"
      ]
    },
    {
      "name": "context-budgeter",
      "path": "prompt-packs/context-budgeter.md",
      "description": "内部 context budget prompt pack：恢复任务时生成 minimal resume_load_plan 和 on-demand loading 计划。",
      "variables": [
        "GLOBAL_TASK_NO",
        "RUN_ID",
        "TASK_CONTEXT_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "ROUTE_PHASE",
        "NEXT_NEED"
      ]
    },
    {
      "name": "verification-orchestrator",
      "path": "prompt-packs/verification-orchestrator.md",
      "description": "内部 verification gate prompt pack：生成 acceptance matrix 和 completion_decision。",
      "variables": [
        "GLOBAL_TASK_NO",
        "RUN_ID",
        "ACCEPTANCE_CRITERIA",
        "CHANGED_FILES",
        "RUNTIME_TRACE",
        "EVIDENCE_MANIFEST",
        "AVAILABLE_COMMANDS"
      ]
    },
    {
      "name": "change-impact-reviewer",
      "path": "prompt-packs/change-impact-reviewer.md",
      "description": "内部 change impact prompt pack：有 diff 时生成 Change Impact Report 和 rollback plan。",
      "variables": [
        "CHANGED_FILES",
        "DIFF_SUMMARY",
        "ACCEPTANCE_CRITERIA",
        "ALLOWED_PATHS",
        "NO_TOUCH_PATHS",
        "VERIFICATION_EVIDENCE"
      ]
    },
    {
      "name": "ci-adapter",
      "path": "prompt-packs/ci-adapter.md",
      "description": "内部 CI adapter prompt pack：识别项目 CI 和测试命令，并映射失败。",
      "variables": [
        "IMPLEMENTATION_ROOT",
        "KNOWN_CI_FILES",
        "PACKAGE_HINTS",
        "FAILURE_OUTPUT",
        "ROUTE_PHASE"
      ]
    },
    {
      "name": "environment-doctor",
      "path": "prompt-packs/environment-doctor.md",
      "description": "内部 environment doctor prompt pack：诊断依赖、运行时版本、sandbox 差异和服务启动阻塞。",
      "variables": [
        "IMPLEMENTATION_ROOT",
        "COMMAND_OR_SERVICE",
        "FAILURE_SUMMARY",
        "REQUIRED_RUNTIMES",
        "SANDBOX_CONTEXT"
      ]
    }
  ]
}
```
