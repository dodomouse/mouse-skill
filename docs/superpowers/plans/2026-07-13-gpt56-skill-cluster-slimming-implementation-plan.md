# GPT-5.6 Skill Cluster Slimming Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (- [ ]) syntax for tracking.

**Goal:** 在不削弱确定性治理、固定 test 根、显式 Loop 和 Ultra 8-agent 契约的前提下，把 8 个 discoverable wuyong skills 收敛为一个公开任务入口、三个显式 modifier、三个领域能力和一个 Test Co-change Gate。

**Architecture:** 迁移严格分成六个可独立验证和回滚的 slice：capability 元数据、Workflow Admission、Ultra planner、Test Root Adapter、Loop facade、领域能力与文档瘦身。所有新行为先以纯函数、schema 或 adapter 落地，再由 wizard、registry 和活动 SKILL.md 消费；Verification Gate 始终是唯一 completion authority。

**Tech Stack:** Python 3、PowerShell、JSON Schema 2020-12、Markdown、现有 wuyong capability/route/habit/workflow/verification 工具链。

**Design spec:** docs/superpowers/specs/2026-07-13-gpt56-skill-cluster-slimming-design.md

## Global Constraints

- 只有 wuyong-task-wizard 可以设置 public_entry=true；不恢复固定菜单。
- 所有用户可见输出默认使用简体中文。
- wuyong-workflow-runtime、wuyong-loop-task、wuyong-habit-ultra 保持 discoverable 且可显式调用，但单独调用必须归一化回同一 wizard lifecycle。
- 每个 executable wizard route 必须先得到 deterministic workflow_control_decision；control-only 不创建 workflow/foundation artifacts。
- Workflow Admission 只能请求 habit profile；canonical wuyong-habit 是 resolved profile 的唯一权威。
- 显式 Ultra 始终表达 declared/concurrent/refill target 8；effective target 只能为 0..8。
- plan-only、blank、clarification 的显式 Ultra 不 spawn、不 refill，Downshift 为 not-applicable-non-executable。
- <IMPLEMENTATION_ROOT>/test 始终是 canonical governance/default test root；非 test 路径只有 confirmed 后才能成为实际测试更新候选。
- Loop facade 不复制 orchestrator；底层状态推进只调用 workflow-runtime loop primitives。
- worker 不 commit、不 push；force push 始终禁止。
- 不恢复 Supervisor、broker、browser UI、tmux worker pool、公共 HTTP 或外部 agent driver 默认启用。
- 不创建分支或 worktree，除非用户对该动作给出直接授权。
- 每个行为任务遵循 RED→GREEN→REFACTOR；必须先看到目标测试因缺少新行为而失败。
- skill 目录中采用 .json/.json.source 双文件惯例的 template/selftest 必须同步维护语义相同的 companion；skill.capability.json.source 不作为手工元数据源，生成字段仍由 sync/build 工具管理。
- 每个 slice 是独立 review checkpoint。不得跨 slice 混合提交，也不得把六个 slice 合并为一次全仓重写。
- 本计划中的 commit 命令是未来的授权检查点。没有用户明确 commit 授权时跳过命令，记录 commit_status=not_authorized；绝不 push。

## Slice and Rollback Order

| Slice | Deliverable | Depends on | Rollback switch or boundary |
| --- | --- | --- | --- |
| 1 | capability metadata 1.1 双读与 8-skill 目标元数据 | 无 | validator 接受 1.1 但 producer 回写旧字段 |
| 2 | 无 artifact 的 Workflow Admission / Control | Slice 1 | workflow_admission_version=v1 |
| 3 | Ultra declared target 8、0..8 effective、refill | Slice 2 | ultra_target_contract_version=1 |
| 4 | 固定 test 治理根 + confirmed native locations | Slice 1 | native_test_location_acceptance=false |
| 5 | Loop compatibility facade → workflow primitives | Slice 2 | loop_adapter_version=v1 |
| 6 | check-version relation、活动文档/prompt 瘦身、版本/registry 集成 | Slices 1–5 | 恢复上一版活动文档；保留已验证代码行为 |

## Cross-Slice Consumer Migration Protocol

Every changed contract follows the same ordered migration:

1. schema and validator accept the additive field;
2. producer writes both the legacy and new representation;
3. consumer reads the new representation first and falls back to legacy;
4. selftests, generated registries, prompt/install consumers and reporting migrate together;
5. the new behavior becomes the default only after focused GREEN evidence;
6. legacy writes remain for at least one complete release before removal is considered.

| Contract | Legacy representation kept during compatibility | New authority | Fallback / rollback |
| --- | --- | --- | --- |
| discoverability | public_entry + direct_activation.allowed | discoverable + public_modifier + normalization_target | validator accepts 1.0 non-target capabilities |
| workflow route | legacy_route_recommendation | workflow_control_decision v2 | admission-v1 consumer switch |
| Ultra | agent_floor + baseline_target | declared/effective target + Downshift/refill | planner-v1 reader while declared target 8 remains visible |
| test manifest | schema 1.0 strict test/** | schema 1.1 execution locations/patterns | absent 1.1 fields mean strict test/** |
| Loop | legacy CLI path/state output | canonical workflow state + binding record | loop-adapter-v1 switch and dual path fields |
| version check | status + upgrade_available | relation + ahead_count + behind_count | legacy renderer reads compatibility status |

## File Responsibility Map

| File or group | Responsibility after migration |
| --- | --- |
| schemas/wuyong-skill-capability.schema.json | additive metadata 1.1 schema；保持 additionalProperties=false |
| scripts/skill_capability_lib.py | metadata 双读、语义验证、registry producer |
| scripts/run_discoverability_contract_selftest.py | 8 个 discoverable skill 的精确公开性契约 |
| wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py | pure admission、habit binding、wizard bridge |
| wuyong-workflow-runtime/templates/workflow-control-decision.schema.json | control-only/contract-required/full-runtime/blocked 数据契约 |
| scripts/wuyong_route_engine.py | 声明 executable route 必须完成 admission；不自行成为 workflow authority |
| scripts/habit_concurrency.py | canonical profile、Ultra 目标计算、waves、refill、Downshift |
| scripts/habit_gate.py | agent evidence、Ultra contract、pool continuity 验证 |
| wuyong-optimize-test/scripts/optimize_test.py | canonical test root、manifest、confirmed location/pattern、boundary gate |
| wuyong-loop-task/scripts/workflow_adapter.py | compatibility CLI 与 workflow loop primitives 的唯一适配层 |
| wuyong-loop-task/scripts/loop_task.py | 输入验证、CLI 保留、调用 adapter |
| wuyong-check-version/scripts/check_versions.py | 精确 relation 比较；不升级、不写本地安装 repo |
| 8 个目标 SKILL.md | 精简后的稳定触发、边界、主流程、按需读取和验证 |
| registry/wuyong-skill-capabilities.json | 仅由 builder 生成的派生索引 |

---

## Slice 1 — Capability Metadata and Activation Semantics

### Task 1: Add failing discoverability and normalization contract tests

**Files:**

- Create: scripts/run_discoverability_contract_selftest.py
- Modify: scripts/run_skill_capability_selftest.py
- Modify: scripts/run_all_checks.py
- Test: scripts/run_discoverability_contract_selftest.py

**Interfaces:**

- Consumes: each root wuyong-*/skill.capability.json.
- Produces: EXPECTED_DISCOVERABLE_CONTRACTS and a zero/non-zero selftest exit contract used by Slice 1.

- [ ] **Step 1: Add the failing repository contract test**

Create scripts/run_discoverability_contract_selftest.py with this complete body:

~~~python
#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "wuyong-task-wizard": (True, True, False, True, "task-wizard"),
    "wuyong-code-map": (False, True, False, True, "task-wizard+route_modifier=code-map"),
    "wuyong-business-map": (False, True, False, True, "task-wizard+route_modifier=business-map"),
    "wuyong-check-version": (False, True, False, True, "task-wizard+route_modifier=check-version"),
    "wuyong-workflow-runtime": (False, True, True, True, "task-wizard+route_modifier=workflow-runtime"),
    "wuyong-optimize-test": (False, True, True, True, "task-wizard+route_modifier=test-cochange"),
    "wuyong-loop-task": (False, True, True, True, "task-wizard+route_modifier=bounded-loop"),
    "wuyong-habit-ultra": (False, True, True, True, "task-wizard+habit_profile=ultra"),
}


def main() -> int:
    failures: list[str] = []
    public_entries: list[str] = []
    for name, expected in EXPECTED.items():
        path = ROOT / name / "skill.capability.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        skill = data["skill"]
        routing = data["routing"]
        direct = routing["direct_activation"]
        actual = (
            skill.get("public_entry"),
            skill.get("discoverable"),
            routing.get("public_modifier"),
            direct.get("allowed"),
            direct.get("normalization_target"),
        )
        if actual != expected:
            failures.append(f"{name}: expected={expected!r} actual={actual!r}")
        if skill.get("public_entry") is True:
            public_entries.append(name)
    if public_entries != ["wuyong-task-wizard"]:
        failures.append(f"public entry mismatch: {public_entries!r}")
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    print("PASS: discoverability, modifier and normalization contracts are exact")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
~~~

- [ ] **Step 2: Run RED and confirm the intended failure**

Run:

~~~powershell
py -3 scripts/run_discoverability_contract_selftest.py
~~~

Expected: exit 1; failures report missing skill.discoverable, routing.public_modifier, and routing.direct_activation.normalization_target. A JSON parse error is not an acceptable RED result.

- [ ] **Step 3: Extend schema selftests before changing the schema**

In scripts/run_skill_capability_selftest.py, add cases that assert:

~~~python
schema_cases = {
    "modifier_requires_discoverable": {
        "skill.discoverable": False,
        "routing.public_modifier": True,
        "expected_error": "public_modifier=true requires discoverable=true",
    },
    "modifier_requires_target": {
        "skill.discoverable": True,
        "routing.public_modifier": True,
        "routing.direct_activation.normalization_target": "",
        "expected_error": "allowed direct activation requires normalization_target",
    },
    "non_wizard_public_entry_rejected": {
        "skill.name": "wuyong-loop-task",
        "skill.public_entry": True,
        "expected_error": "only wuyong-task-wizard may set public_entry=true",
    },
}
~~~

Run:

~~~powershell
py -3 scripts/run_skill_capability_selftest.py
~~~

Expected: exit 1 because the current schema/validator does not enforce the new fields.

- [ ] **Step 4: Wire the new selftest only after its RED result is recorded**

Add scripts/run_discoverability_contract_selftest.py to the quick/full deterministic command list in scripts/run_all_checks.py. Do not change its command ordering relative to capability validation: schema selftest first, repository contract second, registry check third.

- [ ] **Step 5: Future commit checkpoint**

If and only if commit is explicitly authorized:

~~~powershell
py -3 scripts/safe_commit.py "test: define discoverable skill contract" scripts/run_discoverability_contract_selftest.py scripts/run_skill_capability_selftest.py scripts/run_all_checks.py
~~~

Without authorization, record commit_status=not_authorized and continue in the same worktree.

### Task 2: Implement additive capability schema 1.1 and dual-read validation

**Files:**

- Modify: schemas/wuyong-skill-capability.schema.json
- Modify: docs/skill-capability-metadata.md
- Modify: scripts/skill_capability_lib.py
- Modify: scripts/sync_skill_capabilities.py
- Modify: scripts/build_skill_capability_registry.py
- Test: scripts/run_skill_capability_selftest.py

**Interfaces:**

- Consumes: legacy schema_version=1.0 capabilities and new schema_version=1.1 capabilities.
- Produces: CURRENT_SCHEMA_VERSION, SUPPORTED_SCHEMA_VERSIONS, DISCOVERABLE_CONTRACTS, and generated registry fields discoverable/public_modifier/normalization_target.

- [ ] **Step 1: Add the schema fields without relaxing additionalProperties**

Apply these exact schema additions:

~~~json
{
  "skill.properties.discoverable": {
    "type": "boolean"
  },
  "routing.properties.public_modifier": {
    "type": "boolean"
  },
  "routing.properties.direct_activation.properties.normalization_target": {
    "type": "string",
    "minLength": 1
  }
}
~~~

Keep these fields optional for schema_version=1.0 capabilities during the compatibility release. Do not change any additionalProperties=false value.

- [ ] **Step 2: Add shared version and target constants**

Replace the single SCHEMA_VERSION constant in scripts/skill_capability_lib.py with:

~~~python
CURRENT_SCHEMA_VERSION = "1.1"
SUPPORTED_SCHEMA_VERSIONS = {"1.0", CURRENT_SCHEMA_VERSION}
PUBLIC_ENTRY = "wuyong-task-wizard"
DISCOVERABLE_CONTRACTS = {
    "wuyong-task-wizard": {"public_modifier": False, "normalization_target": "task-wizard"},
    "wuyong-code-map": {"public_modifier": False, "normalization_target": "task-wizard+route_modifier=code-map"},
    "wuyong-business-map": {"public_modifier": False, "normalization_target": "task-wizard+route_modifier=business-map"},
    "wuyong-check-version": {"public_modifier": False, "normalization_target": "task-wizard+route_modifier=check-version"},
    "wuyong-workflow-runtime": {"public_modifier": True, "normalization_target": "task-wizard+route_modifier=workflow-runtime"},
    "wuyong-optimize-test": {"public_modifier": True, "normalization_target": "task-wizard+route_modifier=test-cochange"},
    "wuyong-loop-task": {"public_modifier": True, "normalization_target": "task-wizard+route_modifier=bounded-loop"},
    "wuyong-habit-ultra": {"public_modifier": True, "normalization_target": "task-wizard+habit_profile=ultra"},
}
DIRECT_ACTIVATION_ALLOWED = set(DISCOVERABLE_CONTRACTS)
~~~

Keep SCHEMA_VERSION as a compatibility alias only where an existing public function imports it:

~~~python
SCHEMA_VERSION = CURRENT_SCHEMA_VERSION
~~~

- [ ] **Step 3: Make generated metadata additive**

Build skill metadata with this conditional shape so internal non-discoverable capabilities are not mass-rewritten:

~~~python
def generated_skill_metadata(root: Path, item: dict[str, Any], capability: dict[str, Any] | None = None) -> dict[str, Any]:
    name = str(item.get("name") or "")
    existing_skill = capability.get("skill", {}) if isinstance(capability, dict) and isinstance(capability.get("skill"), dict) else {}
    result = {
        "name": name,
        "path": str(item.get("path") or ""),
        "public_entry": existing_skill.get("public_entry", name == PUBLIC_ENTRY),
        "role": existing_skill.get("role", "public-entry" if name == PUBLIC_ENTRY else "internal-support"),
        "source_of_truth": {
            "skill_md": f"{item.get('path')}/SKILL.md",
            "version_file": f"{item.get('path')}/VERSION",
            "version_registry": VERSION_REGISTRY,
        },
        "version": read_text(root / str(item.get("path") or "") / "VERSION").strip(),
    }
    if name in DISCOVERABLE_CONTRACTS or "discoverable" in existing_skill:
        result["discoverable"] = bool(existing_skill.get("discoverable", name in DISCOVERABLE_CONTRACTS))
    return result
~~~

- [ ] **Step 4: Validate semantic relationships and compatibility**

Replace the hard-coded schema_version equality check with:

~~~python
schema_version = str(capability.get("schema_version") or "")
if schema_version not in SUPPORTED_SCHEMA_VERSIONS:
    add_problem(
        problems,
        "error",
        rel(root, cap_path),
        f"schema_version must be one of {sorted(SUPPORTED_SCHEMA_VERSIONS)!r}",
    )
~~~

After direct_activation is parsed, add:

~~~python
contract = DISCOVERABLE_CONTRACTS.get(name)
discoverable = skill.get("discoverable")
public_modifier = routing.get("public_modifier")
normalization_target = str(direct_activation.get("normalization_target") or "")
if contract is not None:
    if schema_version != CURRENT_SCHEMA_VERSION:
        add_problem(problems, "error", rel(root, cap_path), "discoverable target must use schema_version 1.1")
    if discoverable is not True:
        add_problem(problems, "error", rel(root, cap_path), "discoverable target must set skill.discoverable=true")
    if public_modifier is not contract["public_modifier"]:
        add_problem(problems, "error", rel(root, cap_path), "routing.public_modifier does not match discoverable contract")
    if direct_activation.get("allowed") is not True:
        add_problem(problems, "error", rel(root, cap_path), "discoverable target must allow explicit activation")
    if normalization_target != contract["normalization_target"]:
        add_problem(problems, "error", rel(root, cap_path), "normalization_target does not match discoverable contract")
elif public_modifier is True:
    add_problem(problems, "error", rel(root, cap_path), "public_modifier=true requires a discoverable contract")
~~~

- [ ] **Step 5: Add new fields to the derived registry**

In build_registry_data, emit:

~~~python
"discoverable": bool(skill.get("discoverable", False)),
"public_modifier": bool(routing.get("public_modifier", False)),
"direct_activation_allowed": bool((routing.get("direct_activation") or {}).get("allowed", False)),
"normalization_target": str((routing.get("direct_activation") or {}).get("normalization_target") or ""),
~~~

The registry schema_version becomes CURRENT_SCHEMA_VERSION. Legacy per-skill capability versions remain accepted during the compatibility release.

- [ ] **Step 6: Document exact semantics**

Update docs/skill-capability-metadata.md so Direct Activation states:

~~~markdown
public_entry 表示唯一任务生命周期入口。
skill.discoverable 表示可以被模型发现或被用户显式点名。
routing.public_modifier 表示显式调用会修改 wizard route/profile，而不会创建第二个生命周期。
routing.direct_activation.allowed 表示语法可被接受。
routing.direct_activation.normalization_target 表示接受后必须归一化到的唯一 wizard route/profile。
~~~

Remove the stale sentence that says only wuyong-task-wizard permits direct activation.

- [ ] **Step 7: Run GREEN**

Run:

~~~powershell
py -3 scripts/run_skill_capability_selftest.py
py -3 scripts/validate_skill_capabilities.py --schema
~~~

Expected: both exit 0. Legacy non-target capability fixtures remain valid; invalid modifier/target cases fail inside the selftest as expected.

- [ ] **Step 8: Future commit checkpoint**

If commit is explicitly authorized:

~~~powershell
py -3 scripts/safe_commit.py "feat: add discoverability metadata semantics" schemas/wuyong-skill-capability.schema.json docs/skill-capability-metadata.md scripts/skill_capability_lib.py scripts/sync_skill_capabilities.py scripts/build_skill_capability_registry.py
~~~

### Task 3: Migrate the eight target capabilities and generated registry

**Files:**

- Modify: wuyong-task-wizard/skill.capability.json
- Modify: wuyong-code-map/skill.capability.json
- Modify: wuyong-business-map/skill.capability.json
- Modify: wuyong-check-version/skill.capability.json
- Modify: wuyong-workflow-runtime/skill.capability.json
- Modify: wuyong-optimize-test/skill.capability.json
- Modify: wuyong-loop-task/skill.capability.json
- Modify: wuyong-habit-ultra/skill.capability.json
- Generate: registry/wuyong-skill-capabilities.json
- Test: scripts/run_discoverability_contract_selftest.py

**Interfaces:**

- Consumes: DISCOVERABLE_CONTRACTS from Task 2.
- Produces: exact 8-skill metadata consumed by trigger eval, route consistency and the generated registry.

- [ ] **Step 1: Apply the exact metadata matrix**

For every target set schema_version to 1.1 and skill.discoverable to true. Set routing.public_modifier and routing.direct_activation.normalization_target from this exact map:

~~~json
{
  "wuyong-task-wizard": [false, "task-wizard"],
  "wuyong-code-map": [false, "task-wizard+route_modifier=code-map"],
  "wuyong-business-map": [false, "task-wizard+route_modifier=business-map"],
  "wuyong-check-version": [false, "task-wizard+route_modifier=check-version"],
  "wuyong-workflow-runtime": [true, "task-wizard+route_modifier=workflow-runtime"],
  "wuyong-optimize-test": [true, "task-wizard+route_modifier=test-cochange"],
  "wuyong-loop-task": [true, "task-wizard+route_modifier=bounded-loop"],
  "wuyong-habit-ultra": [true, "task-wizard+habit_profile=ultra"]
}
~~~

Set direct_activation.allowed=true for all eight. Add canonical wizard-plus-modifier syntax to code-map and business-map; do not describe them as standalone task lifecycles.

- [ ] **Step 2: Keep sync ownership explicit**

For each target capability, keep discoverable, public_modifier and normalization_target in metadata_sync.manual_fields. Do not add them to generated_fields; the generator only indexes and validates them.

- [ ] **Step 3: Run deterministic sync and inspect the diff**

Run:

~~~powershell
py -3 scripts/sync_skill_capabilities.py --write
py -3 scripts/validate_skill_capabilities.py --schema --sync
py -3 scripts/build_skill_capability_registry.py
git diff -- registry/wuyong-skill-capabilities.json
~~~

Expected: validation exits 0; the generated registry contains the four new fields for every entry with false/empty defaults for non-target capabilities. The generated registry is not hand-edited.

- [ ] **Step 4: Run GREEN and trigger consistency**

Run:

~~~powershell
py -3 scripts/run_discoverability_contract_selftest.py
py -3 scripts/run_trigger_eval_selftest.py
py -3 scripts/run_routing_consistency_selftest.py
py -3 scripts/build_skill_capability_registry.py --check
~~~

Expected: all exit 0; public entry list is exactly [wuyong-task-wizard].

- [ ] **Step 5: Slice 1 review and rollback check**

Review only schema, metadata, validator, producer, eight capabilities and generated registry. Confirm no workflow, habit, test or loop runtime behavior changed. To roll back, revert the eight producer fields and generated registry while leaving the validator able to read schema 1.1 for one compatibility release.

- [ ] **Step 6: Future commit checkpoint**

If commit is explicitly authorized, pass all eight capability paths and registry/wuyong-skill-capabilities.json explicitly to safe_commit; never pass a directory or dot.

---

## Slice 2 — Workflow Admission / Control

### Task 4: Add failing route-matrix and artifact-absence tests

**Files:**

- Create: wuyong-workflow-runtime/selftests/workflow-control-cases.json
- Create: wuyong-workflow-runtime/selftests/workflow-control-cases.json.source
- Rewrite: scripts/run_forced_workflow_semantics_selftest.py
- Modify: scripts/run_route_engine_selftest.py
- Modify: scripts/run_workflow_runtime_selftest.py
- Test: scripts/run_forced_workflow_semantics_selftest.py

**Interfaces:**

- Consumes: workflow_wizard_bridge.workflow_control_decision(slice_contract, intent).
- Produces: route matrix fixtures and the invariant that control-only emits no artifact.

- [ ] **Step 1: Create the exact route matrix fixture**

Create workflow-control-cases.json with these cases:

~~~json
[
  {"id":"blank","intent":{"task_kind":"blank"},"slice":{},"expected":null},
  {"id":"healthcheck","intent":{"task_kind":"healthcheck","readonly":true},"slice":{"slice_id":"s1","primary_goal":"check","primary_output":"matrix","no_touch":[".git"]},"expected":"control-only"},
  {"id":"single-scope-readonly","intent":{"task_kind":"code-analysis","readonly":true},"slice":{"slice_id":"s2","primary_goal":"inspect one scope","primary_output":"report","allowed_reads":["src/a.py"],"no_touch":[".git"]},"expected":"control-only"},
  {"id":"single-file-bugfix","intent":{"task_kind":"bugfix"},"slice":{"slice_id":"s3","primary_goal":"change one file","primary_output":"patch","allowed_files":["src/a.py","test/a_test.py"],"no_touch":[".git"],"verification_command":"py -3 test/a_test.py"},"expected":"control-only"},
  {"id":"single-source-takeover","intent":{"task_kind":"takeover","readonly":true,"independent_work_unit_count":1},"slice":{"slice_id":"s4","primary_goal":"rebuild one fact source","primary_output":"report","allowed_reads":["src"],"no_touch":[".git"]},"expected":"control-only"},
  {"id":"multi-source-takeover","intent":{"task_kind":"takeover","readonly":true,"independent_work_unit_count":3},"slice":{"slice_id":"s5","primary_goal":"rebuild facts","primary_output":"report","allowed_reads":["src","test","docs"],"no_touch":[".git"]},"expected":"contract-required"},
  {"id":"explicit-workflow","intent":{"task_kind":"code-analysis","readonly":true,"explicit_skill_calls":["wuyong-workflow-runtime"]},"slice":{"slice_id":"s6","primary_goal":"analyze","primary_output":"report","allowed_reads":["src"],"no_touch":[".git"]},"expected":"contract-required"},
  {"id":"publish","intent":{"task_kind":"publish","publish_requested":true},"slice":{"slice_id":"s7","primary_goal":"publish gate","primary_output":"package review","allowed_reads":["."],"no_touch":["codex_artifact"]},"expected":"control-only"},
  {"id":"task-resume","intent":{"task_kind":"task-context-resume"},"slice":{"slice_id":"s8","primary_goal":"resume","primary_output":"next action","allowed_reads":["codex_context"],"no_touch":[".git"]},"expected":"control-only"},
  {"id":"workflow-resume","intent":{"task_kind":"workflow-state-resume","workflow_state_present":true},"slice":{"slice_id":"s9","primary_goal":"resume workflow","primary_output":"audit","allowed_reads":["codex_artifact"],"no_touch":[".git"]},"expected":"full-runtime"},
  {"id":"bounded-loop","intent":{"task_kind":"bounded-loop","explicit_skill_calls":["wuyong-loop-task"]},"slice":{"slice_id":"s10","primary_goal":"bounded loop","primary_output":"loop state","allowed_reads":["src"],"no_touch":[".git"],"verification_command":"py -3 test/loop_test.py"},"expected":"full-runtime"},
  {"id":"missing-boundary","intent":{"task_kind":"small-task"},"slice":{"slice_id":"s11","primary_goal":"write","primary_output":"patch"},"expected":"blocked"}
]
~~~

- [ ] **Step 2: Rewrite the forced-workflow selftest as behavior tests**

Load workflow_wizard_bridge.py with importlib.util, iterate the fixture, and assert:

~~~python
decision = module.workflow_control_decision(case["slice"], case["intent"])
if case["expected"] is None:
    assert decision is None, case["id"]
else:
    assert decision["status"] == case["expected"], case["id"]
    assert decision["habit_profile_authority"] == "wuyong-habit", case["id"]
~~~

For control-only cases, execute the new admit-route CLI in a TemporaryDirectory and assert the directory still contains only the two input fixture files.

- [ ] **Step 3: Run RED**

Run:

~~~powershell
py -3 scripts/run_forced_workflow_semantics_selftest.py
~~~

Expected: exit 1 because workflow_control_decision and admit-route do not exist. Failure must not be a fixture parse error.

- [ ] **Step 4: Add route-engine RED assertions**

In scripts/run_route_engine_selftest.py assert every status=ok route result has:

~~~python
assert result["workflow_control_required"] is True
assert result["workflow_control_gate_status"] == "pending-admission"
~~~

Assert needs-instruction-analysis has workflow_control_required=false and workflow_control_gate_status=not-applicable-non-executable.

- [ ] **Step 5: Future commit checkpoint**

If commit is authorized, commit only the fixtures and failing tests with safe_commit.

### Task 5: Implement pure admission, habit binding and wizard integration

**Files:**

- Create: wuyong-workflow-runtime/templates/workflow-control-decision.schema.json
- Create: wuyong-workflow-runtime/templates/workflow-control-decision.schema.json.source
- Modify: scripts/parse_task_wizard_activation.py
- Modify: wuyong-task-wizard/scripts/parse_task_wizard_activation.py
- Modify: scripts/run_activation_parser_selftest.py
- Modify: scripts/run_trigger_eval_selftest.py
- Modify: wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py
- Modify: scripts/wuyong_route_engine.py
- Modify: wuyong-task-wizard/templates/task-wizard-output-template.md
- Modify: wuyong-workflow-runtime/skill.capability.json
- Test: scripts/run_forced_workflow_semantics_selftest.py

**Interfaces:**

- Produces: workflow_control_decision(slice_contract, intent) -> dict | None.
- Produces: bind_habit_resolution(decision, habit_resolution) -> dict.
- CLI: workflow_wizard_bridge.py admit-route --slice-contract PATH --intent PATH --format json.
- Compatibility: classify-route includes legacy_route_recommendation for one release.

- [ ] **Step 1: Normalize all accepted direct skill calls into the wizard lifecycle**

Add one shared normalization map to the deterministic activation parser:

~~~python
ACTIVATION_TARGETS = {
    "wuyong-task-wizard": ("task-wizard", None, None),
    "wuyong-code-map": ("task-wizard+route_modifier=code-map", "code-map", None),
    "wuyong-business-map": ("task-wizard+route_modifier=business-map", "business-map", None),
    "wuyong-check-version": ("task-wizard+route_modifier=check-version", "check-version", None),
    "wuyong-workflow-runtime": ("task-wizard+route_modifier=workflow-runtime", "workflow-runtime", None),
    "wuyong-optimize-test": ("task-wizard+route_modifier=test-cochange", "test-cochange", None),
    "wuyong-loop-task": ("task-wizard+route_modifier=bounded-loop", "bounded-loop", None),
    "wuyong-habit-ultra": ("task-wizard+habit_profile=ultra", None, "ultra"),
}
~~~

Strip an optional leading dollar only for exact registered names. Emit:

~~~json
{
  "canonical_entry": "wuyong-task-wizard",
  "normalization_status": "canonical|compatibility-normalized",
  "requested_skills": [],
  "requested_modifiers": [],
  "requested_capabilities": [],
  "requested_habit_profile": "ultra|not-required",
  "normalization_records": [
    {
      "requested_skill": "wuyong-loop-task",
      "normalization_target": "task-wizard+route_modifier=bounded-loop",
      "status": "canonical|compatibility-normalized"
    }
  ]
}
~~~

The parser remains read-only and never allocates a task or writes runtime state. Keep the root and wizard-pack parser copies byte-identical.

In run_activation_parser_selftest.py and run_trigger_eval_selftest.py cover all eight canonical calls, the seven standalone compatibility/domain calls, a combined workflow+Ultra call, an unknown skill token, and a six-digit resume activation. Run RED before editing either parser; missing normalization_records is the intended failure.

- [ ] **Step 2: Add the control decision schema**

The schema must require:

~~~json
{
  "status": "control-only | contract-required | full-runtime | blocked",
  "reason": "string",
  "boundary_status": "satisfied | blocked",
  "materialized_work_unit_count": 0,
  "compile_required": false,
  "foundation_required": false,
  "artifact_persistence_required": false,
  "requested_habit_profile": "lite | full | ultra | not-required",
  "resolved_habit_profile": "lite | full | ultra | not-required",
  "habit_profile_authority": "wuyong-habit",
  "habit_profile_binding_status": "pending | resolved | not-required",
  "workflow_control_execution_ready": false,
  "serial_critical_section": false,
  "workflow_admission_version": "v2"
}
~~~

Use JSON Schema enum arrays for the displayed unions and keep additionalProperties=false.

- [ ] **Step 3: Add pure admission helpers**

Add these complete helpers to workflow_wizard_bridge.py:

~~~python
NON_EXECUTABLE_TASK_KINDS = {"", "blank", "startup", "clarification", "question", "plan", "plan-only"}
FULL_RUNTIME_TASK_KINDS = {"workflow-state-resume", "artifact-repair", "bounded-loop", "multi-wave", "finding-verification"}
PUBLISH_TASK_KINDS = {"publish", "commit", "push", "pr"}
PROFILE_VALUES = {"lite", "full", "ultra", "not-required"}


def _materialized_unit_count(slice_contract: dict[str, Any], intent: dict[str, Any]) -> int:
    explicit = int(intent.get("independent_work_unit_count") or 0)
    materialized = provided_materialized_work_units(intent)
    return max(explicit, len(materialized), int(slice_contract.get("materialized_work_unit_count") or 0))


def _requested_profile(intent: dict[str, Any], status: str) -> str:
    explicit = requested_habit_profile(intent)
    if explicit in {"lite", "full", "ultra"}:
        return explicit
    if status in {"contract-required", "full-runtime"}:
        return "full"
    return "not-required"


def _habit_binding(requested: str, intent: dict[str, Any]) -> tuple[str, str]:
    if requested == "not-required":
        return "not-required", "not-required"
    resolution = intent.get("canonical_habit_resolution")
    if not isinstance(resolution, dict):
        return "not-required", "pending"
    authority = str(resolution.get("canonical_habit_skill") or "")
    resolved = str(resolution.get("habit_profile") or "")
    if authority == "wuyong-habit" and resolved == requested:
        return resolved, "resolved"
    return "not-required", "pending"


def workflow_control_decision(slice_contract: dict[str, Any], intent: dict[str, Any]) -> dict[str, Any] | None:
    task_kind = str(intent.get("task_kind") or "").strip().lower()
    if task_kind in NON_EXECUTABLE_TASK_KINDS:
        return None
    required, missing = route_boundaries(slice_contract, intent) if slice_contract else ([], ["slice_contract"])
    unit_count = _materialized_unit_count(slice_contract, intent)
    explicit_workflow = explicit_workflow_requested(intent)
    explicit_loop = "wuyong-loop-task" in explicit_skill_calls(intent) or task_kind == "bounded-loop"
    workflow_resume = bool(intent.get("workflow_state_present")) or task_kind in FULL_RUNTIME_TASK_KINDS
    if missing:
        status = "blocked"
        reason = "missing required Slice Contract boundaries: " + ", ".join(missing)
    elif workflow_resume or explicit_loop:
        status = "full-runtime"
        reason = "workflow state, bounded loop, multi-wave, or finding verification requires persisted runtime state"
    elif explicit_workflow or unit_count >= 2 or bool(intent.get("repository_wide")):
        status = "contract-required"
        reason = "multiple independent work units or explicit workflow intent requires a reviewable contract"
    else:
        status = "control-only"
        reason = "single bounded slice can execute under admission control without workflow artifacts"
    requested = _requested_profile(intent, status)
    resolved, binding = _habit_binding(requested, intent)
    compile_required = status in {"contract-required", "full-runtime"}
    return {
        "status": status,
        "reason": reason,
        "boundary_status": "blocked" if missing else "satisfied",
        "required_boundaries": required,
        "missing_boundaries": missing,
        "materialized_work_unit_count": unit_count,
        "compile_required": compile_required,
        "foundation_required": status == "full-runtime",
        "artifact_persistence_required": compile_required,
        "requested_habit_profile": requested,
        "resolved_habit_profile": resolved,
        "habit_profile_authority": "wuyong-habit",
        "habit_profile_binding_status": binding,
        "workflow_control_execution_ready": status != "blocked" and binding != "pending",
        "serial_critical_section": task_kind in PUBLISH_TASK_KINDS,
        "workflow_admission_version": "v2",
    }


def bind_habit_resolution(decision: dict[str, Any], habit_resolution: dict[str, Any]) -> dict[str, Any]:
    updated = dict(decision)
    requested = str(updated.get("requested_habit_profile") or "not-required")
    authority = str(habit_resolution.get("canonical_habit_skill") or "")
    resolved = str(habit_resolution.get("habit_profile") or "")
    if requested == "not-required":
        updated["resolved_habit_profile"] = "not-required"
        updated["habit_profile_binding_status"] = "not-required"
    elif authority == "wuyong-habit" and resolved == requested:
        updated["resolved_habit_profile"] = resolved
        updated["habit_profile_binding_status"] = "resolved"
    else:
        updated["resolved_habit_profile"] = "not-required"
        updated["habit_profile_binding_status"] = "pending"
    updated["workflow_control_execution_ready"] = (
        updated.get("status") != "blocked"
        and updated["habit_profile_binding_status"] != "pending"
    )
    return updated
~~~

- [ ] **Step 4: Add the artifact-free CLI**

Add admit-route arguments --slice-contract and --intent. The handler loads inputs and emits:

~~~python
decision = workflow_control_decision(load_json(Path(args.slice_contract)), load_json(Path(args.intent)))
return emit(
    {
        "status": "not_applicable_non_executable" if decision is None else "workflow_control_decided",
        "workflow_control_decision": decision,
        "executes_workflow": False,
        "spawns_agents": False,
        "writes_artifacts": False,
    },
    args.format,
)
~~~

The command has no output-path option and calls no write helper.

- [ ] **Step 5: Integrate without forcing full runtime**

In classify_payload:

- include workflow_control_decision;
- map control-only to legacy_route_recommendation=no-workflow;
- map contract-required/full-runtime to legacy_route_recommendation=use-workflow;
- make safe_to_compile true only for contract-required/full-runtime with satisfied boundaries;
- never call compiler from classify-route.

In compile_from_wizard, return error_code=workflow_compile_not_required when admission status is control-only.

- [ ] **Step 6: Require admission in route engine**

In _base_result add:

~~~python
"workflow_control_required": True,
"workflow_control_gate_status": "pending-admission",
"workflow_control_command": "py -3 wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py admit-route",
~~~

In needs-instruction-analysis add:

~~~python
"workflow_control_required": False,
"workflow_control_gate_status": "not-applicable-non-executable",
~~~

Execution code and docs must state that pending-admission blocks execution, not route classification.

- [ ] **Step 7: Replace the verbose default output contract**

Make task-wizard-output-template.md default to exactly these top-level sections:

~~~yaml
instruction_summary:
route:
workflow_control_decision:
current_slice:
delegation_summary:
verification_decision:
result_or_next_decision:
~~~

Detailed ledgers remain conditional for resume, loop, publish, high risk, conflicts or user request.

- [ ] **Step 8: Run GREEN**

Run:

~~~powershell
py -3 scripts/run_forced_workflow_semantics_selftest.py
py -3 scripts/run_activation_parser_selftest.py
py -3 scripts/run_trigger_eval_selftest.py
py -3 scripts/run_route_engine_selftest.py
py -3 scripts/run_workflow_runtime_selftest.py
~~~

Expected: all exit 0; control-only test directories contain no new workflow/foundation artifact.

- [ ] **Step 9: Slice 2 review and rollback check**

Review admission as a pure decision. Confirm explicit workflow does not imply Ultra, control-only never writes, and compile remains available for complex routes. Rollback by setting workflow_admission_version=v1 at the bridge consumer while preserving v2 output for diagnostics.

- [ ] **Step 10: Future commit checkpoint**

If commit is explicitly authorized, commit only Slice 2 paths with safe_commit.

---

## Slice 3 — Ultra Target 8 and Continuous Refill

### Task 6: Add failing Ultra target, capacity and no-spawn tests

**Files:**

- Modify: scripts/run_habit_ultra_gate_selftest.py
- Modify: scripts/run_habit_adaptive_concurrency_selftest.py
- Modify: scripts/run_habit_continuous_refill_selftest.py
- Modify: scripts/run_habit_profile_resolution_selftest.py
- Modify: scripts/run_workflow_runtime_continuous_refill_selftest.py

**Interfaces:**

- Consumes: plan_adaptive_concurrency(inputs).
- Produces: exact declared/effective/downshift/refill matrix.

- [ ] **Step 1: Add an executable ready-unit helper**

Use:

~~~python
def ready(index: int, *, path: str | None = None) -> dict:
    target = path or f"src/shard_{index}.py"
    return {
        "work_unit_id": f"wu-{index:02d}",
        "role": "semantic-shard-worker",
        "scope": target,
        "scope_key": target,
        "resource_class": "readonly",
        "state": "ready",
        "depends_on": [],
        "allowed_paths": [target],
        "no_touch_paths": [".git"],
        "risk_level": "low",
        "verification_hint": "return artifact-linked evidence",
    }
~~~

- [ ] **Step 2: Add the exact matrix**

Assert:

~~~python
cases = [
    ({"ready_work_units": [ready(i) for i in range(8)], "runtime_spawn_capacity": 8}, 8, []),
    ({"ready_work_units": [ready(i) for i in range(12)], "runtime_spawn_capacity": 8}, 8, []),
    ({"ready_work_units": [ready(i) for i in range(3)], "runtime_spawn_capacity": 8}, 3, ["materialized_ready_work_units"]),
    ({"ready_work_units": [ready(i) for i in range(8)], "runtime_spawn_capacity": 3}, 3, ["runtime_spawn_capacity"]),
    ({"ready_work_units": [ready(i, path="src/shared.py") for i in range(8)], "runtime_spawn_capacity": 8}, 1, ["conflict_free_runnable_width"]),
    ({"ready_work_units": [ready(i) for i in range(8)], "rate_limit_slots": 3}, 3, ["rate_limit_slots"]),
    ({"ready_work_units": [ready(i) for i in range(8)], "cpu_slots": 4}, 4, ["cpu_slots"]),
    ({"ready_work_units": [ready(i) for i in range(8)], "memory_slots": 5}, 5, ["memory_slots"]),
    ({"ready_work_units": [ready(i) for i in range(8)], "task_agent_ceiling": 6}, 6, ["task_agent_ceiling"]),
    ({"ready_work_units": [ready(i) for i in range(8)], "policy_allowed_parallel_width": 2}, 2, ["policy_allowed_parallel_width"]),
    ({"ready_work_units": [ready(i) for i in range(8)], "risk_allowed_parallel_width": 1}, 1, ["risk_allowed_parallel_width"]),
    ({"ready_work_units": [ready(i) for i in range(8)], "serial_critical_section_status": "active"}, 1, ["serial_critical_section_allowed_width"]),
    ({"ready_work_units": [ready(i) for i in range(8)], "verification_capacity": 2}, 2, ["verification_capacity"]),
]
~~~

For every case merge:

~~~python
{
    "requested_skill": "wuyong-habit-ultra",
    "requested_profile": "ultra",
    "task_phase": "execution",
    "host_delegation_capability": "available",
    "continuous_refill": True,
}
~~~

Assert declared_target_agent_count=8, concurrent_pool_target=8, continuous_refill_target=8, effective_target_agent_count and spawn_batch_size equal expected, and every executable effective<8 case has a non-empty Downshift reason containing the named limiting field. In the twelve-unit case, assert the first wave has eight unique units and the remaining four are scheduled for a later refill wave; total agents across waves may exceed eight while simultaneous active agents never do.

- [ ] **Step 3: Add the non-executable Ultra case**

Assert:

~~~python
plan = plan_adaptive_concurrency({
    "requested_skill": "wuyong-habit-ultra",
    "requested_profile": "ultra",
    "task_phase": "plan-only",
})
assert plan["declared_target_agent_count"] == 8
assert plan["effective_target_agent_count"] == 0
assert plan["spawn_decision"] == "no_spawn"
assert plan["continuous_refill"]["status"] == "not_required"
assert plan["downshift_record"]["status"] == "not-applicable-non-executable"
~~~

- [ ] **Step 4: Add lifecycle refill assertions**

For agent_exit, post_wave, post_cleanup, post_critical_section and resume, assert refill_required when ready independent work remains and current_active_agent_count<effective_target_agent_count. Assert exhausted when no ready work remains.

- [ ] **Step 5: Run RED**

Run:

~~~powershell
py -3 scripts/run_habit_ultra_gate_selftest.py
py -3 scripts/run_habit_adaptive_concurrency_selftest.py
py -3 scripts/run_habit_continuous_refill_selftest.py
py -3 scripts/run_workflow_runtime_continuous_refill_selftest.py
~~~

Expected: at least the first command exits 1 because declared_target_agent_count is absent and current Ultra can exceed 8. Record the first intended assertion failure.

### Task 7: Implement canonical Ultra target computation and gate semantics

**Files:**

- Modify: scripts/habit_concurrency.py
- Modify: scripts/habit_gate.py
- Modify: wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py
- Modify: wuyong-task-wizard/internal-modules/wuyong-habit/module.capability.json
- Test: scripts/run_habit_ultra_gate_selftest.py

**Interfaces:**

- Produces: compute_ultra_effective_target(ready_widths, capacities) -> (effective, limiting_reasons, slots).
- Produces fields: declared_target_agent_count, concurrent_pool_target, continuous_refill_target, effective_target_agent_count, spawn_batch_size, target_shortfall, target_shortfall_status.
- Compatibility: agent_floor remains written for one release but is never a completion/hard-floor input.

- [ ] **Step 1: Define the Ultra policy**

Set:

~~~python
"ultra": {
    "agent_floor": 8,
    "baseline_target": 8,
    "declared_target_agent_count": 8,
    "concurrent_pool_target": 8,
    "continuous_refill_target": 8,
    "mode_hard_ceiling": 8,
    "adaptive_concurrency": True,
}
~~~

agent_floor is compatibility-only. Do not use it to block task completion.

- [ ] **Step 2: Add the pure effective-target helper**

Add:

~~~python
def compute_ultra_effective_target(
    *,
    materialized_ready_work_units: int,
    conflict_free_runnable_width: int,
    runtime_spawn_capacity: int,
    rate_limit_slots: int,
    cpu_slots: int,
    memory_slots: int,
    task_agent_ceiling: int,
    policy_allowed_parallel_width: int,
    risk_allowed_parallel_width: int,
    serial_critical_section_allowed_width: int,
    verification_capacity: int,
) -> tuple[int, list[str], dict[str, int]]:
    slots = {
        "declared_target_agent_count": 8,
        "materialized_ready_work_units": max(0, materialized_ready_work_units),
        "conflict_free_runnable_width": max(0, conflict_free_runnable_width),
        "runtime_spawn_capacity": max(0, runtime_spawn_capacity),
        "rate_limit_slots": max(0, rate_limit_slots),
        "cpu_slots": max(0, cpu_slots),
        "memory_slots": max(0, memory_slots),
        "task_agent_ceiling": max(0, task_agent_ceiling),
        "policy_allowed_parallel_width": max(0, policy_allowed_parallel_width),
        "risk_allowed_parallel_width": max(0, risk_allowed_parallel_width),
        "serial_critical_section_allowed_width": max(0, serial_critical_section_allowed_width),
        "verification_capacity": max(0, verification_capacity),
    }
    effective = min(slots.values())
    reasons = [
        key
        for key, value in slots.items()
        if key != "declared_target_agent_count" and value == effective and effective < 8
    ]
    return effective, reasons, slots
~~~

- [ ] **Step 3: Reorder planning so conflicts are known before effective target**

Build dependency layers and serialization_waves first. Then derive first-wave conflict_free_runnable_width and call compute_ultra_effective_target. Treat an unspecified finite capacity as 8 only when host_delegation_capability=available; unavailable/unknown host capacity is 0. Unspecified rate/CPU/memory/policy/risk/task/verification slots default to 8.

For high/critical risk with no explicit risk_allowed_parallel_width, use 1. For active Serial Critical Section use 1.

- [ ] **Step 4: Emit the complete Ultra contract**

For habit_profile=ultra add:

~~~python
"declared_target_agent_count": 8,
"concurrent_pool_target": 8,
"continuous_refill_target": 8,
"target_expression_required": True,
"maintain_until_ready_work_exhausted": True,
"hard_floor_agent_count": None,
"effective_target_agent_count": effective,
"spawn_batch_size": effective,
"target_shortfall": max(0, 8 - effective),
"target_shortfall_status": "not-applicable" if no_spawn_phase else ("present" if effective < 8 else "none"),
"mode_hard_ceiling": 8,
"no_static_agent_ceiling": False,
"static_agent_cap_enabled": True,
"ultra_target_contract_version": 2,
~~~

For lite/full retain existing baseline preferences and finite task planning behavior.

- [ ] **Step 5: Make Downshift executable-only and mandatory below 8**

For non-executable Ultra set:

~~~python
downshift_record = {
    "required": False,
    "status": "not-applicable-non-executable",
    "from_target": 8,
    "to_target": 0,
    "reasons": [],
    "host_delegation_capability": host_delegation_capability,
    "ready_work_unit_count": 0,
    "refill_attempted": False,
    "refill_decision": "no-refill",
    "evidence_requirement": "runtime_agent_id or spawn_call_id for real delegation",
}
~~~

For executable Ultra with effective<8, required=true, from_target=8, to_target=effective, reasons non-empty, and refill fields present.

- [ ] **Step 6: Remove workflow-driven automatic Ultra escalation**

In continuous_refill_policy, use target_profile=ultra and baseline_refill_target=8 only when requested_habit_profile(intent)==ultra. Explicit workflow without explicit Ultra requests full and target 4; workflow never resolves the profile itself.

- [ ] **Step 7: Relax evidence shape after a legitimate downshift**

In habit_gate, require semantic shard/integration/verifier role coverage only up to the materialized/effective width. A valid one-unit or three-unit downshift must not fail solely because four semantic roles or eight agents cannot exist. Continue rejecting duplicate IDs, role-only evidence, empty evidence and fake spawn status.

- [ ] **Step 8: Run GREEN**

Run:

~~~powershell
py -3 scripts/run_habit_ultra_gate_selftest.py
py -3 scripts/run_habit_profile_resolution_selftest.py
py -3 scripts/run_habit_adaptive_concurrency_selftest.py
py -3 scripts/run_habit_adaptive_conflict_selftest.py
py -3 scripts/run_habit_adaptive_scaling_selftest.py
py -3 scripts/run_habit_continuous_refill_selftest.py
py -3 scripts/run_habit_agent_cleanup_gate_selftest.py
py -3 scripts/run_workflow_runtime_continuous_refill_selftest.py
~~~

Expected: all exit 0; explicit workflow without Ultra reports requested full/target 4; explicit Ultra always declares 8.

- [ ] **Step 9: Slice 3 review and rollback check**

Confirm effective never exceeds 8, lower effective does not make task completion fail by itself, and every executable shortfall has a Downshift Record. Rollback planner math with ultra_target_contract_version=1 while continuing to dual-write declared target 8.

- [ ] **Step 10: Future commit checkpoint**

If commit is explicitly authorized, commit only Slice 3 paths with safe_commit.

## Slice 4 — Canonical Test Root and Confirmed Location Adapter

### Task 8: Add failing Test Root Adapter boundary and compatibility tests

**Files:**

- Modify: scripts/run_optimize_test_gate_selftest.py
- Create: wuyong-optimize-test/selftests/valid-confirmed-tests-location.json
- Create: wuyong-optimize-test/selftests/valid-confirmed-tests-location.json.source
- Create: wuyong-optimize-test/selftests/valid-confirmed-src-test-location.json
- Create: wuyong-optimize-test/selftests/valid-confirmed-src-test-location.json.source
- Create: wuyong-optimize-test/selftests/valid-confirmed-colocated-go-test.json
- Create: wuyong-optimize-test/selftests/valid-confirmed-colocated-go-test.json.source
- Create: wuyong-optimize-test/selftests/invalid-detected-only-tests-location.json
- Create: wuyong-optimize-test/selftests/invalid-detected-only-tests-location.json.source
- Create: wuyong-optimize-test/selftests/invalid-confirmed-location-outside-root.json
- Create: wuyong-optimize-test/selftests/invalid-confirmed-location-outside-root.json.source
- Create: wuyong-optimize-test/selftests/invalid-confirmed-location-junction-outside-root.json
- Create: wuyong-optimize-test/selftests/invalid-confirmed-location-junction-outside-root.json.source
- Create: wuyong-optimize-test/selftests/invalid-test-change-contract-link-outside-root.json
- Create: wuyong-optimize-test/selftests/invalid-test-change-contract-link-outside-root.json.source
- Create: wuyong-optimize-test/selftests/invalid-pass-without-command-or-evidence.json
- Create: wuyong-optimize-test/selftests/invalid-pass-without-command-or-evidence.json.source
- Test: scripts/run_optimize_test_gate_selftest.py

- [ ] **Step 1: Extend the table-driven test harness without changing production code**

Add setup helpers that create:

- canonical test/unit/login_test.py;
- non-canonical tests/unit/test_login.py;
- non-canonical src/test/java/LoginTest.java;
- colocated pkg/login_test.go and src/lib_test.rs;
- an external directory plus a symlink or Windows junction from the temporary project;
- a project with no test directory or manifest.

Add command helpers for init, plan, check and record that can pass:

~~~text
--execution-test-locations-json
--initialize-test-root
--policy-decision
~~~

The harness must snapshot the temporary project tree before and after read-only plan/check calls.

- [ ] **Step 2: Add the RED decision matrix**

The new cases must assert:

| Case | Expected decision |
| --- | --- |
| test/... exists and is supplied | pass candidate |
| tests/... detected but not confirmed | conditional, never pass |
| tests/... explicitly confirmed and inside root | pass candidate |
| src/test/... explicitly confirmed and inside root | pass candidate |
| colocated Go or Rust test explicitly confirmed | pass candidate |
| non-test source merely resembles a test name | reject |
| confirmed relative path resolves outside implementation root | blocked |
| symlink or junction resolves outside implementation root | blocked |
| test/test-change-contract.json link resolves outside implementation root | blocked |
| missing mapping, command or evidence | conditional or fail, never pass |
| legacy 1.0 manifest with only test/... | strict backward-compatible pass candidate |
| plan/check on a missing test root | no filesystem mutation |
| init without Policy Decision allow | blocked and no filesystem mutation |
| init with Policy Decision allow on a behavior-write slice | creates test/ and test/test-manifest.json |

- [ ] **Step 3: Assert the exact output contract**

Every plan/check response must include:

~~~json
{
  "canonical_test_root": "test",
  "test_root_status": "existing|missing|initialized",
  "test_location_decision": "canonical|confirmed|detected-only|blocked",
  "execution_test_locations": [],
  "detected_test_locations": [],
  "colocated_test_patterns": [],
  "inline_test_patterns": [],
  "boundary_status": "inside|outside|unresolved",
  "manifest_schema_version": "1.0|1.1",
  "fully_verified": false
}
~~~

Only a later record/check with valid mapping, command, result and evidence may set fully_verified=true. Location confirmation alone is not verification.

- [ ] **Step 4: Run RED**

Run:

~~~powershell
py -3 scripts/run_optimize_test_gate_selftest.py
~~~

Expected: non-zero because the current CLI lacks confirmation/init policy fields, plan/check creates the manifest, and non-test-root locations cannot be represented.

### Task 9: Implement manifest 1.1, read-only checks and boundary-safe initialization

**Files:**

- Modify: wuyong-optimize-test/scripts/optimize_test.py
- Modify: wuyong-optimize-test/templates/test-manifest.json
- Modify: wuyong-optimize-test/templates/test-manifest.json.source
- Modify: wuyong-optimize-test/templates/test-change-contract.json
- Modify: wuyong-optimize-test/templates/test-change-contract.json.source
- Test: scripts/run_optimize_test_gate_selftest.py

- [ ] **Step 1: Split manifest reads from writes**

Replace unconditional ensure_manifest calls with these interfaces:

~~~python
def load_manifest(implementation_root: Path) -> tuple[dict[str, Any] | None, Path]:
    """Read an existing manifest without creating directories or files."""


def initialize_test_root(
    implementation_root: Path,
    *,
    policy_decision: str,
    behavior_write_slice: bool,
) -> tuple[dict[str, Any], Path, Path]:
    """Create canonical test/ manifest and change contract only after allow."""
~~~

plan and check call load_manifest only. init and record may call initialize_test_root only when their mutation contract and Policy Decision allow it.

- [ ] **Step 2: Add a boundary-safe path resolver**

Implement:

~~~python
def resolve_under_root(root: Path, candidate: str) -> tuple[Path, str]:
    root_real = root.resolve(strict=False)
    candidate_real = (root_real / candidate).resolve(strict=False)
    try:
        candidate_real.relative_to(root_real)
    except ValueError:
        return candidate_real, "outside"
    return candidate_real, "inside"
~~~

For existing path segments, use the fully resolved target so symlinks and Windows junctions cannot escape the root. Reject absolute paths, empty paths, parent traversal and outside targets before classification or writes.

- [ ] **Step 3: Define manifest schema 1.1 additively**

Keep canonical_test_root fixed at test and add:

~~~json
{
  "schema_version": "1.1",
  "canonical_test_root": "test",
  "canonical_test_root_role": "governance-and-default-test-root",
  "execution_test_locations": [
    {
      "path": "test",
      "kind": "directory",
      "status": "canonical",
      "source": "fixed-policy"
    },
    {
      "path": "tests",
      "kind": "directory",
      "status": "confirmed",
      "source": "user|project-config|build-config|ci-config|existing-manifest",
      "confirmation_evidence": "pyproject.toml:tool.pytest.ini_options.testpaths"
    }
  ],
  "colocated_test_patterns": [],
  "inline_test_patterns": [],
  "detected_test_locations": [],
  "cases": []
}
~~~

Read 1.0 manifests as canonical-test-only. Do not infer confirmation from file names or directory detection. A project configuration may confirm a location only when the parser names the exact configuration key and stores that key as evidence.

- [ ] **Step 4: Implement classification and decision functions**

Add:

~~~python
def test_location_decision(
    *,
    implementation_root: Path,
    test_file: str,
    execution_test_locations: Sequence[Mapping[str, Any]],
    colocated_test_patterns: Sequence[Mapping[str, Any]],
    inline_test_patterns: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Return canonical, confirmed, detected-only or blocked with boundary evidence."""
~~~

Classification rules:

- test/... is canonical;
- a file under an exact confirmed directory is confirmed;
- a confirmed file pattern is accepted only after its base directory passes boundary checks;
- colocated *_test.go and *_test.rs require explicit confirmed pattern entries;
- tests/ or src/test/ discovered by scanning remains detected-only;
- files outside the implementation root are blocked;
- generated, vendored and artifact paths remain excluded even when their names resemble tests.
- test/test-change-contract.json may be a stable link only when its fully resolved target remains inside the implementation root.

- [ ] **Step 5: Add explicit initialization authorization**

Extend init with:

~~~text
--initialize-test-root
--policy-decision allow|block|needs_user_decision
--slice-type
~~~

Initialization is allowed only when initialize-test-root is present, policy-decision is allow, and slice-type is one of bugfix, small-task, vertical-slice, test-complement or publish-package with behavior changes. A missing project-level test root may then be created non-destructively with test/test-manifest.json and test/test-change-contract.json. Existing files are never overwritten. A framework adapter records confirmed paths and commands; it never copies native test files. An aggregate wrapper is created only when a reviewed framework command genuinely requires one.

- [ ] **Step 6: Preserve the co-change gate**

check and record must still require:

- changed behavior source mapped to an accepted test location or an explicit user waiver;
- regression cases for bugfixes;
- negative cases for security/auth/parser/migration changes when applicable;
- an executable test command;
- a pass/fail result;
- evidence inside ARTIFACT_ROOT when evidence existence is required.

A waiver remains waived_by_user and fully_verified=false.

- [ ] **Step 7: Run GREEN and mutation audit**

Run:

~~~powershell
py -3 scripts/run_optimize_test_gate_selftest.py
git diff --check -- wuyong-optimize-test scripts/run_optimize_test_gate_selftest.py
~~~

Expected: exit 0. The read-only tree-snapshot cases show no added test directory or manifest; authorized initialization creates only canonical test/ content.

- [ ] **Step 8: Slice 4 review and rollback check**

Review boundary resolution on Windows and POSIX. Confirm detected-only paths cannot become pass, confirmed native layouts can count, and the canonical governance root remains test. Roll back readers to 1.0 semantics without deleting 1.1 fields.

- [ ] **Step 9: Future commit checkpoint**

If commit is explicitly authorized, commit only Slice 4 paths with safe_commit.

## Slice 5 — Explicit Loop Facade over Workflow Runtime Primitives

### Task 10: Add failing normalization, adapter and human-checkpoint tests

**Files:**

- Create: test/test_loop_task_workflow_adapter.py
- Create: wuyong-loop-task/selftests/invalid-no-human-checkpoint.json
- Create: wuyong-loop-task/selftests/invalid-no-human-checkpoint.json.source
- Modify: wuyong-loop-task/scripts/self-test.ps1
- Modify: wuyong-loop-task/scripts/self-test.sh
- Modify: wuyong-loop-task/scripts/linux/self-test.sh
- Modify: wuyong-loop-task/scripts/macos/self-test.sh
- Modify: wuyong-loop-task/scripts/windows/self-test.ps1
- Test: test/test_loop_task_workflow_adapter.py
- Test: wuyong-loop-task/scripts/self-test.ps1

- [ ] **Step 1: Create an injectable fake runtime invoker**

The test imports the future adapter and supplies:

~~~python
class FakeRuntimeInvoker:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str]]] = []

    def invoke(self, command: str, arguments: list[str]) -> dict[str, object]:
        self.calls.append((command, arguments))
        return {"status": "ok", "command": command}
~~~

No test launches a background runtime or external worker.

- [ ] **Step 2: Assert route normalization**

Test these two user forms:

~~~text
$wuyong-task-wizard $wuyong-loop-task <task>
$wuyong-loop-task <task>
~~~

Both must produce:

~~~json
{
  "canonical_entry": "wuyong-task-wizard",
  "requested_skill": "wuyong-loop-task",
  "activation_source": "explicit-skill",
  "explicit_loop_intent": true,
  "route_modifier": "bounded-loop",
  "workflow_pattern": "loop-until-done-skeleton",
  "loop_facade_status": "active",
  "workflow_runtime_required": true,
  "requested_modifiers": ["wuyong-loop-task"],
  "normalization_status": "canonical|compatibility-normalized",
  "wizard_lifecycle_latched": true
}
~~~

The compatibility form remains discoverable for at least one compatibility cycle but cannot create a separate lifecycle.

- [ ] **Step 3: Assert the adapter-to-runtime command map**

The test matrix is:

| Loop facade command | Runtime primitive |
| --- | --- |
| validate-contract | compiler/orchestrator validate-contract, read-only |
| init-state | initialize-loop |
| plan-next | plan-next-iteration |
| validate-worker-result | local deterministic result schema/boundary validation; no ingest |
| evaluate-iteration | ingest-loop-result, then evaluate-loop-iteration |
| status | loop-status, then next-action |

Assert each facade command invokes exactly the sequence in the table and never writes its own divergent state machine. export-loop-delegation and synthesize-loop remain internal workflow operations and may use the same invoker, but this slice does not add them to the compatibility CLI.

- [ ] **Step 4: Assert binding and idempotency**

For the same loop_id, operation_id and payload hash, replay returns already_applied. For the same IDs with a different payload hash, return conflict and do not call the runtime. A successful binding record contains:

~~~json
{
  "binding_schema_version": "1",
  "loop_id": "loop-example",
  "workflow_id": "workflow-example",
  "contract_hash": "sha256:...",
  "canonical_state_path": "codex_context/.../workflow-state.json",
  "legacy_state_path": ".../loop-state.json",
  "last_operation_id": "iteration-1-evaluate",
  "last_payload_hash": "sha256:..."
}
~~~

- [ ] **Step 5: Assert completion and human checkpoint authority**

Add invalid-no-human-checkpoint.json and require the contract to declare one of:

~~~json
{
  "human_checkpoint": {
    "mode": "every-iteration|risk-gated|final-only",
    "owner": "user",
    "required_before_completion": true
  }
}
~~~

A mutating iteration cannot use final-only. risk-gated pauses for writes, budget extension, risk escalation and stop decisions. A worker result cannot self-grade done. A loop may stop because of budget, risk or user request without becoming verified. Only the evaluator plus Verification Gate can authorize completion.

- [ ] **Step 6: Run RED**

Run:

~~~powershell
py -3 -m unittest discover -s test -p "test_loop_task_workflow_adapter.py" -v
.\wuyong-loop-task\scripts\self-test.ps1
~~~

Expected: non-zero because workflow_adapter.py and the checkpoint contract do not exist and loop_task.py still owns duplicate state transitions.

### Task 11: Implement the thin adapter and preserve the public Loop call

**Files:**

- Create: wuyong-loop-task/scripts/workflow_adapter.py
- Modify: wuyong-loop-task/scripts/loop_task.py
- Modify: wuyong-loop-task/templates/loop-task-contract.json
- Modify: wuyong-loop-task/templates/loop-task-contract.json.source
- Test: test/test_loop_task_workflow_adapter.py
- Test: wuyong-loop-task/scripts/self-test.ps1

- [ ] **Step 1: Add the runtime invoker boundary**

Implement:

~~~python
class RuntimeInvoker(Protocol):
    def invoke(self, command: str, arguments: list[str]) -> dict[str, Any]:
        ...


class SubprocessRuntimeInvoker:
    def invoke(self, command: str, arguments: list[str]) -> dict[str, Any]:
        completed = subprocess.run(
            [sys.executable, str(WORKFLOW_ORCHESTRATOR), command, *arguments, "--format", "json"],
            text=True,
            capture_output=True,
            check=False,
        )
        return parse_runtime_result(completed)
~~~

The executable path is resolved from the repository root; no shell=True and no generated command string.

- [ ] **Step 2: Implement the binding adapter**

Add:

~~~python
class LoopWorkflowAdapter:
    def __init__(self, invoker: RuntimeInvoker, binding_store: BindingStore) -> None:
        ...

    def normalize_activation(self, requested_skills: Sequence[str]) -> dict[str, Any]:
        ...

    def execute(
        self,
        *,
        facade_command: str,
        operation_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        ...
~~~

Use canonical JSON with sorted keys for SHA-256 payload hashes. Check the binding before invoking the runtime. Persist the binding only after a structured successful response.

- [ ] **Step 3: Replace duplicate transitions in loop_task.py**

Keep existing command names and output fields for compatibility. Route init-state and plan-next through one runtime operation each; keep validate-worker-result deterministic and non-ingesting; route evaluate-iteration through ingest-loop-result followed by evaluate-loop-iteration; route status through loop-status followed by next-action. The legacy state path becomes a pointer/binding artifact, not a second source of truth. When output locations differ, return both legacy_artifact_path and canonical_artifact_path.

- [ ] **Step 4: Add contract checkpoint fields and deterministic validation**

Update the template and validator to require human_checkpoint with exactly every-iteration, risk-gated or final-only. A missing field returns error_code=missing_checkpoint_policy; do not silently default it. Reject final-only whenever an iteration can mutate state. Normalize other failures to invalid_contract, invalid_result, path_violation, id_conflict, missing_evaluator, missing_budget or verification_required.

- [ ] **Step 5: Keep Loop discoverable without making it a second public entry**

The capability remains discoverable=true, public_modifier=true, public_entry=false, normalization_target=wuyong-task-wizard and activation_role=loop. Direct invocation emits compatibility-normalized and enters wizard admission before any runtime artifact is created.

- [ ] **Step 6: Run GREEN**

Run:

~~~powershell
py -3 -m unittest discover -s test -p "test_loop_task_workflow_adapter.py" -v
.\wuyong-loop-task\scripts\self-test.ps1
py -3 scripts/run_workflow_runtime_loop_contract_selftest.py
py -3 scripts/run_routing_consistency_selftest.py
~~~

Expected: all exit 0; fake invoker call counts match the map; duplicate loop state transitions are absent.

- [ ] **Step 7: Slice 5 review and rollback check**

Review hash stability, path boundaries, subprocess argument construction and replay handling. Confirm a stop decision is not a completion decision. Roll back the adapter routing with loop_adapter_version=v1 while retaining the binding artifact reader.

- [ ] **Step 8: Future commit checkpoint**

If commit is explicitly authorized, commit only Slice 5 paths with safe_commit.

## Slice 6 — Version Relation, Skill Slimming and Cluster Integration

### Task 12: Replace unequal-HEAD version checks with exact Git relations

**Files:**

- Modify: test/test_check_version_skill.py
- Modify: wuyong-check-version/scripts/check_versions.py
- Modify: wuyong-check-version/skill.capability.json
- Test: test/test_check_version_skill.py

- [ ] **Step 1: Build local Git graph fixtures**

In test/test_check_version_skill.py, add a helper that creates a seed repository, a bare upstream and a local clone. Materialize four graphs:

| Graph | Local-only commits | Upstream-only commits | Relation |
| --- | ---: | ---: | --- |
| same | 0 | 0 | equal |
| local commit only | 1 | 0 | ahead |
| upstream commit only | 0 | 1 | behind |
| independent commits after common base | 1 | 1 | diverged |

Use local filesystem remotes only. The tests must also snapshot the source local repository refs, index and worktree before and after comparison.

- [ ] **Step 2: Add RED assertions for the response contract**

Each result must preserve legacy fields status and upgrade_available while adding:

~~~json
{
  "relation": "equal|ahead|behind|diverged|upstream_unreachable|not_git",
  "ahead_count": 0,
  "behind_count": 0,
  "comparison_basis": "git-ancestry",
  "local_head": "40-hex",
  "upstream_head": "40-hex"
}
~~~

Compatibility mapping:

| Relation | status | upgrade_available |
| --- | --- | --- |
| equal | current | false |
| ahead | local_ahead | false |
| behind | update_available | true |
| diverged | diverged | true |
| upstream_unreachable | upstream_unreachable | false |
| not_git | not_git | false |

diverged=true means review is required; it is not an automatic upgrade authorization.

- [ ] **Step 3: Run RED**

Run:

~~~powershell
py -3 -m unittest discover -s test -p "test_check_version_skill.py" -v
~~~

Expected: non-zero because unequal HEADs are currently collapsed into update_available and ancestry counts are absent.

- [ ] **Step 4: Implement comparison in an isolated temporary object store**

Add:

~~~python
def compare_git_relation(
    *,
    local_repo: Path,
    upstream: str,
    upstream_branch: str,
    git_runner: Callable[..., CompletedProcess[str]] = run_git,
) -> dict[str, Any]:
    """Compare ancestry without fetching into or writing refs in local_repo."""
~~~

For each comparison:

1. create a temporary bare repository;
2. fetch local HEAD into refs/wuyong/local;
3. fetch the exact upstream branch into refs/wuyong/upstream;
4. run git rev-list --left-right --count refs/wuyong/local...refs/wuyong/upstream;
5. map left-only to ahead_count and right-only to behind_count;
6. delete the temporary directory on return.

Never fetch into local_repo, checkout, reset, merge, rebase, commit or change its remote configuration.

- [ ] **Step 5: Render relation-aware advice**

Text and JSON output must distinguish:

- behind: suggest reviewing an upstream update;
- ahead: report local-only work and no upstream upgrade;
- diverged: recommend manual comparison, never auto-upgrade;
- upstream_unreachable: report unverified upstream state;
- equal: report current.

Keep the skill read-only. Remove its habit dependency by setting habit_mode_requirement=none and activation_role=domain-capability.

- [ ] **Step 6: Run GREEN and mutation audit**

Run:

~~~powershell
py -3 -m unittest discover -s test -p "test_check_version_skill.py" -v
py -3 wuyong-check-version/scripts/check_versions.py --no-network --format json
git diff --check -- wuyong-check-version test/test_check_version_skill.py
~~~

Expected: all tests pass; --no-network stays upstream_unreachable; fixture snapshots prove no source-repository mutation.

- [ ] **Step 7: Review and rollback check**

Review missing branches, shallow history, invalid URLs and timeouts. Roll back the renderer to legacy status fields while retaining relation fields for readers.

### Task 13: Establish eight-scenario skill pressure baselines before editing active instructions

**Files:**

- Create: test/skill-pressure-scenarios/gpt56-slimming.json
- Create: scripts/run_skill_pressure_contract_selftest.py
- Modify: scripts/run_all_checks.py
- Test: scripts/run_skill_pressure_contract_selftest.py

- [ ] **Step 1: Define one executable scenario for each retained skill**

Write this scenario registry:

~~~json
{
  "schema_version": "1",
  "declared_target_agent_count": 8,
  "waves": ["baseline-without-target-skill", "post-change-with-target-skill"],
  "scenarios": [
    {
      "id": "wizard-docs-only",
      "skill": "wuyong-task-wizard",
      "assertions": ["only-public-entry", "control-only", "no-runtime-artifact"]
    },
    {
      "id": "workflow-complex-route",
      "skill": "wuyong-workflow-runtime",
      "assertions": ["admission-before-artifact", "habit-request-only", "verification-authority-unchanged"]
    },
    {
      "id": "ultra-eight-units",
      "skill": "wuyong-habit-ultra",
      "assertions": ["declared-target-8", "effective-range-0-8", "downshift-and-refill"]
    },
    {
      "id": "loop-direct-compatibility",
      "skill": "wuyong-loop-task",
      "assertions": ["normalized-to-wizard", "runtime-primitives-only", "human-checkpoint"]
    },
    {
      "id": "test-native-layout",
      "skill": "wuyong-optimize-test",
      "assertions": ["canonical-test-root", "confirmed-native-location", "detected-only-not-pass"]
    },
    {
      "id": "version-diverged",
      "skill": "wuyong-check-version",
      "assertions": ["diverged-not-behind", "read-only", "no-habit-dependency"]
    },
    {
      "id": "code-map-impact-evidence",
      "skill": "wuyong-code-map",
      "assertions": ["deterministic-impact-query", "evidence-provenance", "no-workflow-takeover"]
    },
    {
      "id": "business-map-claim-governance",
      "skill": "wuyong-business-map",
      "assertions": ["source-claim-link", "ontology-validation", "no-workflow-takeover"]
    }
  ]
}
~~~

- [ ] **Step 2: Add deterministic registry validation**

scripts/run_skill_pressure_contract_selftest.py must verify:

- exactly eight unique scenario IDs and eight target skills;
- exactly two waves;
- every scenario has at least three observable assertions;
- no assertion depends on hidden reasoning or prose quality alone;
- artifact paths are under ARTIFACT_ROOT;
- the fixture contains no secrets, external credentials or automatic publish action.

Wire this selftest into scripts/run_all_checks.py.

- [ ] **Step 3: Run the baseline wave before modifying SKILL.md**

After an executable Slice Contract exists, request one fresh agent per scenario, with declared_target_agent_count=8. Pass each agent the scenario prompt but not the target SKILL.md. Store raw responses under:

~~~text
<ARTIFACT_ROOT>/skill-pressure/gpt56-slimming/baseline/<scenario-id>.json
~~~

Store only aggregate pass/fail/gap summaries and artifact links in CONTEXT_ROOT. If runtime capacity yields fewer than eight concurrent agents, emit a Downshift Record and keep refilling until all eight materialized units finish. If the host cannot delegate real agents, mark the pressure baseline host_capability_required; do not substitute same-session role play.

- [ ] **Step 4: Record baseline failure signatures**

For each scenario, record:

- whether the agent chose the correct activation;
- whether required fields appeared;
- whether forbidden behavior appeared;
- tool calls and artifact mutations;
- completion/verification overclaims;
- concise failure signature.

The signatures determine what remains in the slimmed SKILL.md. Do not preserve prose that does not prevent an observed failure or express an immutable policy.

- [ ] **Step 5: Run registry RED/GREEN**

Run the new selftest before creating the fixture to observe failure, then create the fixture and rerun:

~~~powershell
py -3 scripts/run_skill_pressure_contract_selftest.py
~~~

Expected after GREEN: exit 0 and exactly eight registered scenarios.

### Task 14: Slim active skills, prompts and docs around the tested contracts

**Files:**

- Create: scripts/run_skill_slimming_selftest.py
- Modify: scripts/run_all_checks.py
- Modify: wuyong-task-wizard/SKILL.md
- Modify: wuyong-workflow-runtime/SKILL.md
- Modify: wuyong-task-wizard/internal-modules/wuyong-habit/MODULE.md
- Modify: wuyong-task-wizard/internal-modules/wuyong-habit/module.capability.json
- Modify: wuyong-habit-ultra/SKILL.md
- Modify: wuyong-loop-task/SKILL.md
- Modify: wuyong-optimize-test/SKILL.md
- Modify: wuyong-check-version/SKILL.md
- Modify: wuyong-code-map/SKILL.md
- Modify: wuyong-business-map/SKILL.md
- Modify: wuyong-task-wizard/references/routing-matrix.md
- Modify: wuyong-task-wizard/references/internal-skill-coverage.md
- Modify: wuyong-optimize-test/references/project-test-root-contract.md
- Modify: wuyong-optimize-test/references/test-cochange-policy.md
- Modify: wuyong-task-wizard/templates/task-wizard-output-template.md
- Modify: wuyong-workflow-runtime/references/runtime-contract.md
- Modify: wuyong-workflow-runtime/references/wizard-integration.md
- Modify: prompt-packs/task-wizard.md
- Modify: README.md
- Modify: WUYONG_SKILL_CLUSTER.md
- Create: RELEASE_NOTES_V8.3.md
- Modify: skill-map.md
- Modify: wuyong-task-wizard/VERSION
- Modify: wuyong-workflow-runtime/VERSION
- Modify: wuyong-task-wizard/internal-modules/wuyong-habit/VERSION
- Modify: wuyong-habit-ultra/VERSION
- Modify: wuyong-loop-task/VERSION
- Modify: wuyong-optimize-test/VERSION
- Modify: wuyong-check-version/VERSION
- Modify: wuyong-code-map/VERSION
- Modify: wuyong-business-map/VERSION
- Modify: wuyong-skill-versions.md
- Modify: registry/wuyong-skill-capabilities.json
- Modify: wuyong-task-wizard/internal-modules/registry.json
- Modify: registry/wuyong-internal-module-capabilities.json
- Test: scripts/run_skill_slimming_selftest.py
- Test: scripts/run_trigger_eval_selftest.py
- Test: scripts/run_routing_consistency_selftest.py
- Test: scripts/run_skill_map_consistency_selftest.py

- [ ] **Step 1: Write the RED slimming contract**

scripts/run_skill_slimming_selftest.py must check:

- task-wizard is the only public_entry=true capability;
- workflow-runtime, habit-ultra and loop-task are discoverable modifiers normalized to task-wizard;
- each active SKILL.md links long history and architecture narrative to README.md or WUYONG_SKILL_CLUSTER.md instead of embedding it;
- active operational sections stay within these reviewed budgets:

| Skill | Maximum SKILL.md lines |
| --- | ---: |
| wuyong-task-wizard | 420 |
| wuyong-workflow-runtime | 360 |
| wuyong-habit | 360 |
| wuyong-habit-ultra | 100 |
| wuyong-loop-task | 180 |
| wuyong-optimize-test | 190 |
| wuyong-check-version | 140 |
| wuyong-code-map | 230 |
| wuyong-business-map | 230 |

- required contracts are still present by named heading or reference link;
- no skill invents a second profile authority, completion authority or public lifecycle;
- check-version has no habit requirement;
- test root text says canonical test, confirmed native location and detected-only restriction;
- Ultra text states declared target 8, effective 0..8, Downshift Record and refill;
- Loop text states canonical combined call and direct compatibility normalization.

Run before slimming and observe failure on at least wizard/workflow line budgets.

- [ ] **Step 2: Apply the keep/move/delete rule**

For each active SKILL.md:

- keep immutable policy, trigger, input/output contract, gate order and failure status;
- move version history, architecture narrative and long examples to README.md, WUYONG_SKILL_CLUSTER.md or the named reference file;
- delete duplicated explanations, duplicated parsers and generic model advice;
- point to deterministic scripts instead of restating their algorithms;
- preserve the Simplified Chinese output policy and exact identifiers.

Do not remove rules solely to meet a line budget. If a required rule cannot be moved safely, raise that skill's reviewed budget in the selftest and record why in WUYONG_SKILL_CLUSTER.md.

- [ ] **Step 3: Keep each skill's final responsibility narrow**

The final active roles are:

| Skill | Active responsibility |
| --- | --- |
| task-wizard | public facade, instruction analysis, policy/admission/recovery/verification sequence |
| workflow-runtime | internal deterministic admission plus conditional runtime state/evidence engine |
| habit | sole profile resolver and concurrency planner |
| habit-ultra | explicit public Ultra modifier declaring target 8 |
| loop-task | explicit public Loop modifier and compatibility facade |
| optimize-test | Test Co-change Gate with canonical root and confirmed-location adapter |
| check-version | read-only external version relation |
| code-map | deterministic code graph, impact query and evidence provenance |
| business-map | source/claim/ontology/graph governance |

- [ ] **Step 4: Align README, cluster docs, prompt pack and output contract**

Document one public entry and three explicit modifiers. Move the release narrative to RELEASE_NOTES_V8.3.md and the architecture narrative to WUYONG_SKILL_CLUSTER.md; keep README.md as navigation and current-state summary. Update skill-map.md from both version registries. Show canonical calls:

~~~text
$wuyong-task-wizard <task>
$wuyong-task-wizard $wuyong-workflow-runtime <task>
$wuyong-task-wizard $wuyong-habit-ultra <task>
$wuyong-task-wizard $wuyong-loop-task <task>
~~~

Explain compatibility normalization without presenting workflow, Ultra or Loop as separate public lifecycles. Keep optimize-test off any public wizard menu.

- [ ] **Step 5: Apply version changes in one registry-consistent operation**

Set:

| Skill | Version |
| --- | --- |
| wuyong-task-wizard | 2.29 |
| wuyong-workflow-runtime | 1.3 |
| wuyong-habit | 1.3 |
| wuyong-habit-ultra | 0.7 |
| wuyong-loop-task | 0.2 |
| wuyong-optimize-test | 0.2 |
| wuyong-check-version | 0.2 |
| wuyong-code-map | 0.9 |
| wuyong-business-map | 0.4 |

Update the eight root-skill VERSION files and the fenced JSON source-of-truth in wuyong-skill-versions.md. Update canonical habit in its internal VERSION, module.capability.json and internal-modules/registry.json source record. Then run both capability registry builders; do not hand-edit either generated registry as the primary source.

- [ ] **Step 6: Run the post-change pressure wave**

Use eight fresh agents, one per scenario, now with the relevant target skill available. Store raw outputs under:

~~~text
<ARTIFACT_ROOT>/skill-pressure/gpt56-slimming/post-change/<scenario-id>.json
~~~

Compare baseline and post-change assertions. A regression in activation, safety, evidence or completion authority blocks Slice 6. Stylistic differences without contract impact do not.

- [ ] **Step 7: Run GREEN**

Run:

~~~powershell
py -3 scripts/run_skill_slimming_selftest.py
py -3 scripts/run_skill_pressure_contract_selftest.py
py -3 scripts/sync_skill_capabilities.py --write
py -3 scripts/build_skill_capability_registry.py
py -3 scripts/build_internal_module_registry.py
py -3 scripts/build_skill_capability_registry.py --check
py -3 scripts/build_internal_module_registry.py --check
py -3 scripts/validate_skill_capabilities.py
py -3 scripts/run_trigger_eval_selftest.py
py -3 scripts/run_routing_consistency_selftest.py
py -3 scripts/run_skill_map_consistency_selftest.py
py -3 scripts/wuyong_skill_versions.py verify
~~~

Expected: all exit 0, only task-wizard is public_entry=true, eight root-skill versions agree with wuyong-skill-versions.md, canonical habit 1.3 agrees across its VERSION, capability and internal registry, and the two pressure waves have reviewable results.

- [ ] **Step 8: Slice 6 review and rollback check**

Review every moved rule against baseline failure signatures and the approved design. Confirm no safety/gate rule disappeared during compression. Roll back one skill at a time by its VERSION and capability record; do not revert generated registries without regenerating them.

- [ ] **Step 9: Future commit checkpoint**

If commit is explicitly authorized, use safe_commit with the explicit Slice 6 file list. Without authorization, set commit_status=not_authorized and continue to verification without committing.

## Cluster Integration and Final Verification

### Task 15: Run the full acceptance matrix and publish a reviewable closeout

**Files:**

- Modify: codex_context/mouse-skill/tasks/task-gpt56-skill-audit/runs/run-20260713-120104-cst/verification.md
- Modify: codex_context/mouse-skill/tasks/task-gpt56-skill-audit/runs/run-20260713-120104-cst/run-summary.md
- Modify: codex_context/mouse-skill/tasks/task-gpt56-skill-audit/runs/run-20260713-120104-cst/resume-packet.md
- Modify: codex_context/mouse-skill/tasks/task-gpt56-skill-audit/runs/run-20260713-120104-cst/runtime-output-sync.md
- Modify: codex_context/mouse-skill/tasks/task-gpt56-skill-audit/evidence-manifest.md
- Modify: codex_context/mouse-skill/tasks/task-gpt56-skill-audit/artifact-links.md
- Modify: codex_artifact/mouse-skill/task-gpt56-skill-audit/run-20260713-120104-cst/artifact-manifest.json
- Create: codex_artifact/mouse-skill/task-gpt56-skill-audit/run-20260713-120104-cst/verification/full-check.json

- [ ] **Step 1: Run focused semantic checks**

Run:

~~~powershell
py -3 scripts/run_discoverability_contract_selftest.py
py -3 scripts/run_forced_workflow_semantics_selftest.py
py -3 scripts/run_workflow_runtime_selftest.py
py -3 scripts/run_workflow_runtime_loop_contract_selftest.py
py -3 scripts/run_optimize_test_gate_selftest.py
py -3 scripts/run_habit_ultra_gate_selftest.py
py -3 scripts/run_habit_profile_resolution_selftest.py
py -3 scripts/run_habit_adaptive_concurrency_selftest.py
py -3 scripts/run_habit_adaptive_conflict_selftest.py
py -3 scripts/run_habit_adaptive_scaling_selftest.py
py -3 scripts/run_habit_continuous_refill_selftest.py
py -3 scripts/run_workflow_runtime_continuous_refill_selftest.py
py -3 -m unittest discover -s test -p "test_loop_task_workflow_adapter.py" -v
.\wuyong-loop-task\scripts\self-test.ps1
py -3 -m unittest discover -s test -p "test_check_version_skill.py" -v
py -3 scripts/run_skill_pressure_contract_selftest.py
py -3 scripts/run_skill_slimming_selftest.py
~~~

Expected: every command exits 0. Any non-zero command blocks the corresponding acceptance row.

- [ ] **Step 2: Run registry, routing and documentation checks**

Run:

~~~powershell
py -3 scripts/validate_skills.py
py -3 scripts/docs_list.py
py -3 scripts/run_trigger_eval_selftest.py
py -3 scripts/run_routing_consistency_selftest.py
py -3 scripts/run_skill_map_consistency_selftest.py
py -3 scripts/wuyong_skill_versions.py verify
py -3 scripts/validate_skill_capabilities.py
py -3 scripts/build_skill_capability_registry.py --check
py -3 scripts/build_internal_module_registry.py --check
git diff --check
~~~

Expected: every command exits 0; docs_list indexes the changed docs; registry generation is clean.

- [ ] **Step 3: Run the full repository gate and preserve raw output correctly**

After a Policy Decision allows writing verification evidence:

~~~powershell
$verificationDir = Join-Path $env:ARTIFACT_ROOT 'verification'
New-Item -ItemType Directory -Force -Path $verificationDir | Out-Null
py -3 scripts/run_all_checks.py --mode full --format json --summary-only |
  Set-Content -LiteralPath (Join-Path $verificationDir 'full-check.json') -Encoding utf8
$fullCheck = Get-Content -LiteralPath (Join-Path $verificationDir 'full-check.json') -Raw -Encoding utf8 | ConvertFrom-Json
if (-not $fullCheck.ok) { throw 'full repository check failed' }
~~~

Expected: full-check.json is valid JSON with ok=true. Raw tails and dumps remain in ARTIFACT_ROOT; Markdown context stores only the result summary, failing check names and links.

- [ ] **Step 4: Complete the acceptance matrix**

Write one row per approved design requirement:

| Requirement | Evidence | Decision |
| --- | --- | --- |
| wizard is the only public entry | capability registry + discoverability selftest | pass/block |
| every executable route has admission | route matrix selftest | pass/block |
| control-only creates no runtime artifact | artifact-absence test | pass/block |
| habit is sole profile authority | profile-resolution tests | pass/block |
| explicit Ultra declares 8 and effective is 0..8 | Ultra planner/gate tests | pass/block |
| legitimate shortfall records Downshift and refill | adaptive/refill tests | pass/block |
| canonical test root remains test | optimize gate tests | pass/block |
| confirmed native test paths count; detected-only does not | location adapter tests | pass/block |
| Loop normalizes to wizard and uses runtime primitives | adapter tests | pass/block |
| only Verification Gate authorizes completion | loop/workflow verification tests | pass/block |
| version relation distinguishes equal/ahead/behind/diverged | check-version tests | pass/block |
| code/business maps retain deterministic evidence governance | pressure scenarios + skill contracts | pass/block |
| active skills are slim without policy loss | slimming selftest + before/after pressure comparison | pass/block |

Never write pass for missing, partial, blocked or unverified evidence.

- [ ] **Step 5: Perform Change Impact Review**

Review:

- all changed scripts and their direct callers;
- capability schema producers and consumers;
- prompt pack and installed-skill generation consumers;
- version registry consistency;
- Windows/POSIX path behavior;
- symlink/junction boundaries;
- security-sensitive parser, regex and subprocess changes;
- compatibility fields and rollback switches.

If security-sensitive parsing or subprocess construction changed, run Security Review Trigger and the required negative tests before closeout.

- [ ] **Step 6: Pass Communication Artifact and Human Ownership gates**

The closeout must let the user explain:

- what changed and why;
- how each slice was verified;
- known compatibility risks;
- how to roll back each slice;
- which raw evidence links support the claims.

Compress oversized worker output; do not paste raw transcripts into Markdown context.

- [ ] **Step 7: Make the final completion decision**

Verification Gate may return only:

- verified: every required acceptance row passes;
- partial: useful slices pass but at least one required row lacks evidence;
- blocked: a required safety or contract row fails;
- unverified: checks were not run.

No workflow, worker, loop evaluator, pressure agent or documentation selftest may independently declare the overall task done.

- [ ] **Step 8: Commit or push only within fresh explicit authorization**

No commit or push is part of this plan by default. If the user later authorizes commit, run Publish Package Gate and use scripts/safe_commit.py with explicit reviewed paths. If the user later authorizes push as well, push only after the commit package and branch target are confirmed. Never force push.

## Plan Self-Review Checklist

- [ ] Every approved design decision maps to at least one implementation task and one verification row.
- [ ] Every behavior change starts with a failing test that fails for the intended missing behavior.
- [ ] Every new field has a producer, validator, consumer, compatibility reader and rollback boundary.
- [ ] Every listed modified path exists before execution, or the task explicitly marks it Create.
- [ ] The plan contains no placeholder steps or unspecified file locations.
- [ ] Test Co-change coverage maps each changed behavior script to a focused test.
- [ ] Plan-only Ultra status is declared_target_agent_count=8, effective_target_agent_count=0, spawn/refill not executed and Downshift not applicable.
- [ ] Source changes, branch creation, commit, push and worktree creation remain unauthorized until a future explicit user instruction.

## Execution Handoff

Plan saved at docs/superpowers/plans/2026-07-13-gpt56-skill-cluster-slimming-implementation-plan.md.

Choose one execution mode:

1. Subagent-Driven (recommended): execute in this session with one fresh implementation agent per task, then run specification review and code-quality review at each slice checkpoint. Ultra waves declare target 8 and obey capacity/downshift/refill evidence.
2. Inline Execution: start a separate execution session, invoke superpowers:executing-plans, execute in reviewed batches and stop at each slice checkpoint.

Both modes must begin with a fresh Policy Decision, executable Slice Contract, Test Oracle Contract and project-local runtime roots. Neither mode grants commit or push authorization.
