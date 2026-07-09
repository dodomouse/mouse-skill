# Task Wizard Selftest

This directory contains deterministic synthetic fixtures for validating `wuyong-task-wizard`.

Entry point:

```bash
python3 scripts/run_task_wizard_selftest.py
```

The selftest does not call an LLM, does not access real projects, and does not write to `CONTEXT_ROOT`. It verifies thirty synthetic cases and direct source-drift checks:

- empty activation: the wizard shows the eight-item main menu.
- readonly planning: planning_readonly can defer habit activation, must not start agents, and still lists execution upgrade triggers.
- bug menu: bugfix is routed internally, with numbered bug completeness and repair permission options.
- healthcheck menu: healthcheck scope is selected with numbered options, including current `CODEX_HOME` install consistency.
- analysis code menu: the third public menu item opens a five-item code analysis submenu.
- frontend analysis route: frontend analysis routes internally to `wuyong-frontend-business-map` and asks at most five numbered intake questions.
- large project: large/playdown defaults to plan-only and does not enter formal execution directly.
- path/material boundary: allowed paths, no-touch paths and sensitive material risks are asked through numbered options.
- platform support: macOS and Windows 11 healthcheck commands are both represented when `TARGET_PLATFORM=both`.
- context existing nonconforming: existing CONTEXT_ROOT governance is read and followed, with migration proposal options but no direct migration.
- context empty init: empty CONTEXT_ROOT can be initialized after confirmation with README.md, AGENTS.md, Markdown-only governance, artifact links, task-kb and closeout rules.
- artifacts empty init: empty ARTIFACT_ROOT can be initialized after confirmation with README.md, AGENTS.md, artifact-manifest.json and project_slug/task_id/run_id raw evidence governance.
- knowledge existing readme: KNOWLEDGE_ROOT README / AGENTS governance wins and projects/<project> is not forced.
- knowledge empty init: missing KNOWLEDGE_ROOT README offers non-destructive initialization only after confirmation and keeps proposal-first knowledge governance.
- root missing readonly: missing root paths stay blocked and degrade to read-only/current-dialogue output.
- root defaults reuse: saved Codex global CONTEXT_ROOT / ARTIFACT_ROOT / KNOWLEDGE_ROOT defaults are reused without repeatedly asking for the same paths.
- runtime output sync: confirmed roots are treated as runtime recording targets throughout wizard execution, with CONTEXT_ROOT runtime ledger, ARTIFACT_ROOT artifact manifest, and KNOWLEDGE_ROOT proposal-only / blocked reason records for each output.
- wizard session latch continuation: once task-wizard is active in the same conversation, continuation must keep habit, correction, progress and route revalidation semantics.
- progress cadence long wait: execution-drift / progress-cadence corrections require progress updates before and after long tool, test, search or sub-agent waits, without forcing full mode.
- post-task closeout: completed task branches output a closeout checkpoint, Closeout Sync Report, context/docs/knowledge checks, and numbered write options without direct docs writes.
- post-closeout continuation reentry: continuing after closeout must pass Habit Re-Entry Gate and cannot reuse a stale Habit Mode Status.
- same-task command continuation guard: after a task number is active, a plain command such as restarting autotest must run task-context preflight and print resume / habit / correction / progress status before execution.
- task number resume: `$wuyong-task-wizard 123456` enters Task Resume, loads task context, and does not show the ordinary main menu.
- orphan activation: prior Codex / no-context takeover is exposed as the sixth menu item without direct execution or code modification.
- takeover no context: unknown uncommitted changes produce old-task-state options, takeover target options, and a Takeover Report skeleton.
- running risk: possible concurrent Codex activity is classified as running-risk and stays read-only.

Source drift checks read `wuyong-task-wizard/SKILL.md`, `wuyong-task-wizard/references/root-storage-layout.md`, `wuyong-task-wizard/templates/root-migration-proposal-template.md`, `wuyong-task-wizard/templates/path-contract-template.md`, `prompt-packs/task-wizard.md`, `wuyong-task-wizard/templates/task-wizard-output-template.md`, and `wuyong-task-wizard/references/routing-matrix.md` to confirm the closeout hook, root layout contract, code analysis routing, and canonical `wuyong-habit-lite` / `wuyong-habit-full` routing exist while the main menu remains exactly eight public items.
