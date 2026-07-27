#!/usr/bin/env python3
"""Compatibility selftest: workflow continuous-refill execution is retired."""

from __future__ import annotations

from copy import deepcopy
import json
import importlib.util
from pathlib import Path
import sys
import tempfile

from habit_concurrency import plan_adaptive_concurrency


ROOT = Path(__file__).resolve().parents[1]
ORCHESTRATOR_DIR = ROOT / "wuyong-workflow-runtime" / "scripts"
sys.path.insert(0, str(ORCHESTRATOR_DIR))
SPEC = importlib.util.spec_from_file_location(
    "workflow_orchestrator",
    ORCHESTRATOR_DIR / "workflow_orchestrator.py",
)
assert SPEC and SPEC.loader
ORCHESTRATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ORCHESTRATOR)


def write_fake_foundation_ctl(path: Path) -> None:
    path.write_text(
        """#!/usr/bin/env python3
import json
from pathlib import Path
import sys

args = sys.argv[1:]
if "spawn" not in args or "plan" not in args:
    print(json.dumps({"status": "FAIL", "error_code": "unsupported_fake_command"}))
    raise SystemExit(1)
run_id = args[args.index("--run-id") + 1]
work_units_path = Path(args[args.index("--work-units") + 1])
work_units = json.loads(work_units_path.read_text(encoding="utf-8"))["work_units"]
requests = [
    {
        "run_id": run_id,
        "spawn_request_id": f"spawn-{unit['work_unit_id']}",
        "assignment_id": f"assignment-{unit['work_unit_id']}",
        "work_unit_id": unit["work_unit_id"],
        "runtime_agent_id": "",
        "spawn_call_id": "",
        "status": "planned",
        "result_reference": "",
    }
    for unit in work_units
]
print(json.dumps({"status": "planned", "spawn_requests": requests}))
""",
        encoding="utf-8",
    )


def main() -> int:
    problems: list[str] = []
    plan = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "workflow_route_requested": True,
            "continuous_refill": True,
            "closed_agent_count": 3,
            "host_delegation_capability": "available",
            "ready_work_units": [
                {"work_unit_id": "a", "state": "ready", "resource_class": "readonly", "depends_on": []},
                {"work_unit_id": "b", "state": "ready", "resource_class": "readonly", "depends_on": []},
            ],
        }
    )
    refill = plan.get("continuous_refill", {})
    if refill.get("status") != "retired" or refill.get("enabled") is not False:
        problems.append("workflow refill compatibility input must resolve to retired")
    if refill.get("spawn_count") != 0 or refill.get("maintain_until_exhausted") is not False:
        problems.append("retired workflow refill must not create an execution obligation")
    if plan.get("full_load_gate_required") is not False:
        problems.append("workflow must not restore a full-load gate")
    if plan.get("spawn_batch_size") != 2:
        problems.append("independent ready work may still delegate once without maintaining a pool")

    with tempfile.TemporaryDirectory(prefix="wuyong-workflow-independent-") as temp:
        root = Path(temp)
        workflow_root = root / "workflow"
        workflow_root.mkdir()
        runtime_root = root / "runtime"
        runtime_root.mkdir()
        fake_foundation_ctl = root / "foundationctl.py"
        write_fake_foundation_ctl(fake_foundation_ctl)
        prompts = {}
        for work_unit_id in ("facts", "integration", "verifier"):
            prompt = root / f"{work_unit_id}.md"
            prompt.write_text(work_unit_id, encoding="utf-8")
            prompts[work_unit_id] = str(prompt)
        state = {
            "run_id": "run-test",
            "workflow_id": "workflow-test",
            "workflow_root": str(workflow_root),
            "runtime_root": str(runtime_root),
            "foundation_ctl": str(fake_foundation_ctl),
            "worker_prompts": prompts,
            "worker_results": {},
            "worker_assignments": {},
            "foundation_spawn_requests": {},
            "assignment_sequence": 0,
            "work_units": [
                {"work_unit_id": "facts", "role": "facts", "depends_on": [], "allowed_writes": []},
                {
                    "work_unit_id": "integration",
                    "role": "integration",
                    "depends_on": ["facts"],
                    "owned_paths": ["report.md"],
                },
                {
                    "work_unit_id": "verifier",
                    "role": "verification",
                    "depends_on": ["integration"],
                    "allowed_writes": [],
                },
            ],
        }

        def ensure_requests(candidate: dict, label: str) -> bool:
            problem = ORCHESTRATOR.ensure_foundation_spawn_requests(candidate)
            if problem is None:
                return True
            problems.append(f"{label} Foundation request planning failed: {problem}")
            return False

        ensure_requests(state, "initial")
        state_path = root / "workflow-state.json"
        state_path.write_text(json.dumps(state), encoding="utf-8")
        pending = ORCHESTRATOR.pending_worker_items(state, state_path, root / "incoming")
        if [item["work_unit_id"] for item in pending] != ["facts"]:
            problems.append(f"only dependency-ready facts may be exported first: {pending}")
        elif "dependencies" not in pending[0] or "owned_paths" not in pending[0]:
            problems.append("delegation packet items must carry dependencies and owned_paths")

        integration_ready_state = deepcopy(state)
        integration_ready_state["worker_results"] = {
            "facts": {"status": "done", "evidence_links": ["artifact://facts"]}
        }
        ensure_requests(integration_ready_state, "integration-ready")
        blocked_state = deepcopy(integration_ready_state)
        blocked_state["worker_results"] = {}
        state_path.write_text(json.dumps(blocked_state), encoding="utf-8")
        blocked_assignment = blocked_state["foundation_spawn_requests"]["integration"][
            "assignment_id"
        ]
        blocked = ORCHESTRATOR._record_worker_assignment_event_locked(
            state_path,
            event="dispatched",
            work_unit_id="integration",
            assignment_id=blocked_assignment,
            runtime_agent_id="runtime-integration",
        )
        if blocked.get("error_code") != "work_unit_not_independently_ready":
            problems.append(f"dispatch must recheck unsatisfied dependencies: {blocked}")

        failed_dependency_state = dict(state)
        failed_dependency_state["worker_results"] = {
            "facts": {"status": "failed", "evidence_links": ["artifact://failed"]}
        }
        failed_pending = ORCHESTRATOR.pending_worker_items(
            failed_dependency_state,
            state_path,
            root / "incoming",
        )
        if any(item["work_unit_id"] == "integration" for item in failed_pending):
            problems.append("failed dependency results must not release downstream work")

        empty_evidence_state = dict(state)
        empty_evidence_state["worker_results"] = {"facts": {"status": "done", "evidence_links": []}}
        empty_pending = ORCHESTRATOR.pending_worker_items(
            empty_evidence_state,
            state_path,
            root / "incoming",
        )
        if any(item["work_unit_id"] == "integration" for item in empty_pending):
            problems.append("done dependency without evidence must not release downstream work")

        successful_state = integration_ready_state
        successful_pending = ORCHESTRATOR.pending_worker_items(
            successful_state,
            state_path,
            root / "incoming",
        )
        if [item["work_unit_id"] for item in successful_pending] != ["integration"]:
            problems.append(f"successful evidenced dependency should release only its next unit: {successful_pending}")

        glob_prompts = {}
        for work_unit_id in ("glob-a", "glob-b"):
            prompt = root / f"{work_unit_id}.md"
            prompt.write_text(work_unit_id, encoding="utf-8")
            glob_prompts[work_unit_id] = str(prompt)
        glob_state = {
            **state,
            "worker_prompts": glob_prompts,
            "worker_results": {},
            "worker_assignments": {},
            "foundation_spawn_requests": {},
            "work_units": [
                {
                    "work_unit_id": "glob-a",
                    "resource_class": "write_candidate",
                    "depends_on": [],
                    "owned_paths": ["src/*.py"],
                },
                {
                    "work_unit_id": "glob-b",
                    "resource_class": "write_candidate",
                    "depends_on": [],
                    "owned_paths": ["src/a.py"],
                },
            ],
        }
        ensure_requests(glob_state, "glob-ownership")
        glob_pending = ORCHESTRATOR.pending_worker_items(
            glob_state,
            state_path,
            root / "incoming",
        )
        if len(glob_pending) != 1:
            problems.append(f"glob ownership must conservatively conflict with matching concrete paths: {glob_pending}")

        for resource_class in ("write_candidate", "integration", "control"):
            missing_id = f"missing-{resource_class}"
            specific_id = f"specific-{resource_class}"
            missing_prompt = root / f"{missing_id}.md"
            specific_prompt = root / f"{specific_id}.md"
            missing_prompt.write_text(missing_id, encoding="utf-8")
            specific_prompt.write_text(specific_id, encoding="utf-8")
            missing_ownership_state = {
                **state,
                "worker_prompts": {
                    missing_id: str(missing_prompt),
                    specific_id: str(specific_prompt),
                },
                "worker_results": {},
                "worker_assignments": {},
                "foundation_spawn_requests": {},
                "work_units": [
                    {
                        "work_unit_id": missing_id,
                        "resource_class": resource_class,
                        "depends_on": [],
                    },
                    {
                        "work_unit_id": specific_id,
                        "resource_class": "write_candidate",
                        "depends_on": [],
                        "owned_paths": ["src/a.py"],
                    },
                ],
            }
            ensure_requests(
                missing_ownership_state,
                f"{resource_class}-missing-ownership",
            )
            missing_ownership_pending = ORCHESTRATOR.pending_worker_items(
                missing_ownership_state,
                state_path,
                root / "incoming",
            )
            if len(missing_ownership_pending) != 1:
                problems.append(
                    f"{resource_class} without ownership must conservatively conflict with concrete paths: "
                    f"{missing_ownership_pending}"
                )
            elif missing_ownership_pending[0].get("owned_paths") != ["*"]:
                problems.append(f"{resource_class} missing ownership must export global wildcard ownership")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
