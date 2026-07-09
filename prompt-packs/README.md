# Prompt Packs

Prompt packs are copy-ready Codex startup prompts for the Wuyong Skill Cluster.

List available packs:

```bash
python3 scripts/render_prompt_pack.py --list
```

Render a pack:

```bash
python3 scripts/render_prompt_pack.py --name healthcheck
```

Render with a profile:

```bash
python3 scripts/render_prompt_pack.py --name playdown-plan-only --profile profiles/examples/local-dry-run.example.json --var BIG_TASK="Describe the goal"
```

v0.8 execution prompt packs:

- `tdd-slice`
- `diagnose-loop`
- `operation-guardrails`
- `knowledge-distill`

v0.9 execution flow prompt pack:

- `execution-flow-dry-run`

v1.0-rc1 includes 16 required prompt packs. Validate them with:

```bash
python3 scripts/render_prompt_pack.py --list
python3 scripts/run_prompt_pack_selftest.py
```

v1.1 adds the interactive task wizard prompt pack:

```bash
python3 scripts/render_prompt_pack.py --name task-wizard
python3 scripts/render_prompt_pack.py --name task-wizard --var USER_REQUEST="我要做一个任务" --var PROFILE_HINT="unknown" --var KNOWN_PATHS="暂未提供" --var KNOWN_MATERIALS="暂未提供"
```

After v1.1, the required prompt pack set was 17 packs.

v1.3 adds the bugfix discipline prompt pack:

```bash
python3 scripts/render_prompt_pack.py --name bugfix-discipline --var PROJECT=demo --var BUG_SUMMARY="Describe the bug" --var IMPLEMENTATION_ROOT=/tmp/wuyong-prompt-pack/implementation_root --var CONTEXT_ROOT=/tmp/wuyong-prompt-pack/context_root --var ARTIFACT_ROOT=/tmp/wuyong-prompt-pack/artifact_root --var KNOWLEDGE_ROOT=/tmp/wuyong-prompt-pack/knowledge_root --var KNOWN_REPRODUCTION="Describe known reproduction" --var ALLOWED_PATHS="List allowed paths" --var NO_TOUCH_PATHS="List paths not to touch" --var ACCEPTANCE="Describe acceptance"
```

v1.6 adds the internal/default closeout sync prompt pack:

```bash
python3 scripts/render_prompt_pack.py --name closeout-sync --profile profiles/examples/local-dry-run.example.json --var COMPLETED_WORK="Synthetic feature completed" --var CHANGED_FILES="README.md, src/example.py" --var EVIDENCE_MANIFEST="/tmp/wuyong-synthetic/context/evidence-manifest.md" --var SYNC_SCOPE="read-only proposal"
```

v1.8 adds the internal frontend business map prompt pack:

```bash
python3 scripts/render_prompt_pack.py --name frontend-business-map --var PROJECT=demo --var IMPLEMENTATION_ROOT=/tmp/wuyong-prompt-pack/implementation_root --var CONTEXT_ROOT=/tmp/wuyong-prompt-pack/context_root --var ARTIFACT_ROOT=/tmp/wuyong-prompt-pack/artifact_root --var KNOWLEDGE_ROOT=/tmp/wuyong-prompt-pack/knowledge_root --var FRONTEND_STACK=React --var BUSINESS_DOMAIN="Synthetic workflow" --var BUSINESS_KEYWORDS="demo workflow" --var ONLINE_RESEARCH_ALLOWED=no --var TESTCASE_PATHS="synthetic testcase" --var MANUAL_PATHS="synthetic manual" --var OUTPUT_GOAL="Control Semantics Table and Click Path Model" --var ALLOWED_PATHS="read-only" --var NO_TOUCH_PATHS="none" --var ACCEPTANCE="Report contains frontend routes, control semantics, manual mapping, click path model, evidence manifest and gaps"
```

The required prompt pack set is now 19 packs.

V5.0 adds the agent-friendly project starter prompt pack used by the task-wizard explicit optional scaffold gate:

```bash
python3 scripts/render_prompt_pack.py --name agent-friendly-project --var PROJECT_GOAL="Start a synthetic project" --var TARGET_DIR=/tmp/wuyong-synthetic/project --var TARGET_STACK=python --var INCLUDE_CLAUDE_MD=yes --var ALLOWED_PATHS="README.md, AGENTS.md, docs/**, src/**, tests/**" --var NO_TOUCH_PATHS=".env, .env.*, secrets/**, credentials/**, .git/**" --var VALIDATION_COMMANDS="python3 -m pytest" --var CI_NEEDS="GitHub Actions" --var START_MODE=plan-only --var STOP_CONDITIONS="stop before writes unless scaffold is confirmed"
```

The required prompt pack set is now 29 packs.

Prompt packs use `{{VARIABLE}}` placeholders. They do not contain real private paths or real project context.

Real profiles can live outside this repository, for example under `~/.wuyong/profiles/`. Do not commit real sensitive paths, customer information, secrets, or restricted materials to `aiskill`.
