#!/usr/bin/env python3
from __future__ import annotations

import gc
import json
import multiprocessing
import sys
import tempfile
import unittest
from pathlib import Path


MODULE_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_CODE = MODULE_ROOT / "assets" / "runtime"
sys.path.insert(0, str(RUNTIME_CODE))

import agent_result_cache  # noqa: E402
import spawn_driver  # noqa: E402
import worktree_adapter  # noqa: E402


def _race_bind(payload: dict, barrier, queue) -> None:
    barrier.wait(timeout=20)
    queue.put(
        spawn_driver.bind_assignment(
            payload["run_id"],
            payload["spawn_request_id"],
            payload["assignment_id"],
            payload["work_unit_id"],
            runtime_agent_id=payload["runtime_agent_id"],
            runtime_root=Path(payload["runtime_root"]),
        )
    )


def _race_ingest(payload: dict, barrier, queue) -> None:
    barrier.wait(timeout=20)
    queue.put(
        spawn_driver.ingest_result(
            payload["run_id"],
            Path(payload["result_path"]),
            Path(payload["runtime_root"]),
        )
    )


def _race_reconcile(payload: dict, barrier, queue) -> None:
    barrier.wait(timeout=20)
    queue.put(
        spawn_driver.reconcile_unknown(
            payload["run_id"],
            payload["spawn_request_id"],
            payload["assignment_id"],
            payload["work_unit_id"],
            payload["outcome"],
            payload.get("result_reference", ""),
            Path(payload["runtime_root"]),
        )
    )


def unit(
    work_unit_id: str,
    owned_paths: list[str],
    dependencies: list[str] | None = None,
) -> dict:
    return {
        "work_unit_id": work_unit_id,
        "owned_paths": owned_paths,
        "dependencies": dependencies or [],
        "acceptance": [f"{work_unit_id} acceptance"],
        "integration_owner": "integration-owner",
        "resource_class": "readonly",
    }


class RuntimeContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.runtime_root = self.root / "runtime"

    def tearDown(self) -> None:
        gc.collect()
        self.temp.cleanup()

    def write(self, name: str, payload: object) -> Path:
        path = self.root / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def race(self, target, payloads: list[dict]) -> list[dict]:
        context = multiprocessing.get_context("spawn")
        barrier = context.Barrier(len(payloads))
        queue = context.Queue()
        processes = [
            context.Process(target=target, args=(payload, barrier, queue))
            for payload in payloads
        ]
        for process in processes:
            process.start()
        results = [queue.get(timeout=30) for _ in processes]
        for process in processes:
            process.join(timeout=30)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 0)
        queue.close()
        queue.join_thread()
        return results

    def test_no_host_falls_back_unless_real_parallel_is_required(self) -> None:
        work_units = self.write("fallback.json", {"work_units": [unit("one", ["a"])]})
        fallback = spawn_driver.plan("run-fallback", work_units, "host-mediated", self.runtime_root)
        self.assertEqual(fallback["status"], "single_agent_fallback")
        self.assertFalse(fallback["delegation_evidence"])
        blocked = spawn_driver.plan(
            "run-required",
            work_units,
            "host-mediated",
            self.runtime_root,
            real_parallel_required=True,
        )
        self.assertEqual(blocked["status"], "blocked")
        self.assertEqual(blocked["error_code"], "real_parallel_host_unavailable")

    def test_work_unit_contract_dependency_and_path_conflict(self) -> None:
        invalid = self.write("invalid.json", {"work_units": [{"work_unit_id": "invalid"}]})
        result = spawn_driver.plan("run-invalid", invalid, "dry-run", self.runtime_root)
        self.assertEqual(result["error_code"], "missing_work_unit_fields")

        unknown_dependency = self.write(
            "unknown-dependency.json",
            {"work_units": [unit("dependent", ["a"], ["missing"])]},
        )
        result = spawn_driver.plan("run-dependency", unknown_dependency, "dry-run", self.runtime_root)
        self.assertEqual(result["error_code"], "unknown_dependency")

        dependent = self.write(
            "dependent.json",
            {
                "work_units": [
                    unit("root", ["a"]),
                    unit("child", ["a"], ["root"]),
                ]
            },
        )
        result = spawn_driver.plan(
            "run-dependent",
            dependent,
            "host-mediated",
            self.runtime_root,
            host_capability="available",
        )
        self.assertEqual(result["status"], "planned")
        self.assertEqual([item["work_unit_id"] for item in result["spawn_requests"]], ["root"])
        self.assertEqual(result["waiting_on_dependencies"], ["child"])

        conflict = self.write(
            "conflict.json",
            {"work_units": [unit("left", ["src"]), unit("right", ["src/file.py"])]},
        )
        result = spawn_driver.plan(
            "run-conflict",
            conflict,
            "host-mediated",
            self.runtime_root,
            host_capability="available",
        )
        self.assertEqual(result["status"], "single_agent_fallback")
        self.assertEqual(result["reason"], "path_conflict")
        result = spawn_driver.plan(
            "run-conflict-required",
            conflict,
            "host-mediated",
            self.runtime_root,
            host_capability="available",
            real_parallel_required=True,
        )
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["error_code"], "parallel_path_conflict")

    def test_assignment_binding_one_inflight_and_result_evidence(self) -> None:
        work_units = self.write(
            "parallel.json",
            {"work_units": [unit("left", ["left"]), unit("right", ["right"])]},
        )
        planned = spawn_driver.plan(
            "run-parallel",
            work_units,
            "host-mediated",
            self.runtime_root,
            host_capability="available",
            real_parallel_required=True,
        )
        self.assertEqual(planned["status"], "planned")
        left, right = planned["spawn_requests"]
        for request in (left, right):
            for field in (
                "work_unit_id",
                "owned_paths",
                "dependencies",
                "acceptance",
                "integration_owner",
                "assignment_id",
                "runtime_agent_id",
                "spawn_call_id",
                "status",
                "result_reference",
            ):
                self.assertIn(field, request)

        bound_left = spawn_driver.bind_assignment(
            "run-parallel",
            left["spawn_request_id"],
            left["assignment_id"],
            left["work_unit_id"],
            runtime_agent_id="agent-one",
            runtime_root=self.runtime_root,
        )
        self.assertEqual(bound_left["status"], "OK")
        replayed_bind = spawn_driver.bind_assignment(
            "run-parallel",
            left["spawn_request_id"],
            left["assignment_id"],
            left["work_unit_id"],
            runtime_agent_id="agent-one",
            runtime_root=self.runtime_root,
        )
        self.assertEqual(replayed_bind["status"], "OK")
        self.assertTrue(replayed_bind["idempotent"])
        mismatched_bind = spawn_driver.bind_assignment(
            "run-parallel",
            left["spawn_request_id"],
            left["assignment_id"],
            left["work_unit_id"],
            runtime_agent_id="agent-other",
            runtime_root=self.runtime_root,
        )
        self.assertEqual(
            mismatched_bind["error_code"],
            "assignment_agent_identity_mismatch",
        )
        duplicate_inflight = spawn_driver.bind_assignment(
            "run-parallel",
            right["spawn_request_id"],
            right["assignment_id"],
            right["work_unit_id"],
            runtime_agent_id="agent-one",
            runtime_root=self.runtime_root,
        )
        self.assertEqual(duplicate_inflight["error_code"], "agent_identity_already_inflight")
        bound_right = spawn_driver.bind_assignment(
            "run-parallel",
            right["spawn_request_id"],
            right["assignment_id"],
            right["work_unit_id"],
            runtime_agent_id="agent-two",
            runtime_root=self.runtime_root,
        )
        self.assertEqual(bound_right["status"], "OK")

        left_result = {
            "run_id": "wrong-run",
            "spawn_request_id": left["spawn_request_id"],
            "assignment_id": left["assignment_id"],
            "work_unit_id": left["work_unit_id"],
            "runtime_agent_id": "agent-one",
            "spawn_call_id": "",
            "status": "done",
            "result_reference": "artifact://left/result.json",
            "evidence_links": ["artifact://left/evidence.json"],
            "scope": "selftest",
        }
        result_path = self.write("left-result.json", left_result)
        mismatch = spawn_driver.ingest_result("run-parallel", result_path, self.runtime_root)
        self.assertEqual(mismatch["error_code"], "result_run_mismatch")
        left_result["run_id"] = "run-parallel"
        left_result["cache_key"] = "left-cache"
        result_path = self.write("left-result.json", left_result)
        ingested = spawn_driver.ingest_result("run-parallel", result_path, self.runtime_root)
        self.assertEqual(ingested["status"], "OK")
        self.assertFalse(ingested["verified_completion"])
        replayed_ingest = spawn_driver.ingest_result(
            "run-parallel",
            result_path,
            self.runtime_root,
        )
        self.assertEqual(replayed_ingest["status"], "OK")
        self.assertTrue(replayed_ingest["idempotent"])
        mismatched_replay = dict(left_result)
        mismatched_replay["result_reference"] = "artifact://left/replayed.json"
        mismatched_replay_path = self.write(
            "left-result-replayed.json",
            mismatched_replay,
        )
        rejected_replay = spawn_driver.ingest_result(
            "run-parallel",
            mismatched_replay_path,
            self.runtime_root,
        )
        self.assertEqual(
            rejected_replay["error_code"],
            "assignment_result_replay_mismatch",
        )
        cached = agent_result_cache.store(result_path, self.runtime_root)
        self.assertEqual(cached["status"], "stored")
        lookup = agent_result_cache.lookup("left-cache", self.runtime_root)
        self.assertTrue(lookup["evidence_input"])
        self.assertFalse(lookup["verified_completion"])

        next_units = self.write("next.json", {"work_units": [unit("next", ["next"])]})
        next_plan = spawn_driver.plan(
            "run-parallel",
            next_units,
            "host-mediated",
            self.runtime_root,
            host_capability="available",
        )
        next_request = next_plan["spawn_requests"][0]
        reused = spawn_driver.bind_assignment(
            "run-parallel",
            next_request["spawn_request_id"],
            next_request["assignment_id"],
            next_request["work_unit_id"],
            runtime_agent_id="agent-one",
            runtime_root=self.runtime_root,
        )
        self.assertEqual(reused["status"], "OK")

        unknown = spawn_driver.reconcile_unknown(
            "run-parallel",
            right["spawn_request_id"],
            right["assignment_id"],
            right["work_unit_id"],
            "still-unknown",
            runtime_root=self.runtime_root,
        )
        self.assertEqual(unknown["status"], "blocked_unknown_outcome")
        reconciled = spawn_driver.reconcile_unknown(
            "run-parallel",
            right["spawn_request_id"],
            right["assignment_id"],
            right["work_unit_id"],
            "confirmed-completed",
            "artifact://right/result.json",
            self.runtime_root,
        )
        self.assertEqual(reconciled["assignment_status"], "awaiting_result_evidence")
        self.assertFalse(reconciled["verified_completion"])

    def test_worktree_is_risk_driven(self) -> None:
        ordinary = worktree_adapter.decide_isolation(True, [])
        self.assertEqual(ordinary["isolation"], "current-workspace")
        risky = worktree_adapter.decide_isolation(True, ["parallel-writes"])
        self.assertEqual(risky["isolation"], "worktree")
        readonly = worktree_adapter.decide_isolation(False, ["high-risk-change"])
        self.assertEqual(readonly["isolation"], "current-workspace")

    def test_bind_cas_allows_only_one_concurrent_transition(self) -> None:
        work_units = self.write(
            "bind-race.json",
            {"work_units": [unit("first", ["first"]), unit("second", ["second"])]},
        )
        planned = spawn_driver.plan(
            "run-bind-race",
            work_units,
            "host-mediated",
            self.runtime_root,
            host_capability="available",
            real_parallel_required=True,
        )
        first, second = planned["spawn_requests"]
        base = {
            "run_id": "run-bind-race",
            "spawn_request_id": first["spawn_request_id"],
            "assignment_id": first["assignment_id"],
            "work_unit_id": first["work_unit_id"],
            "runtime_root": str(self.runtime_root),
        }
        results = self.race(
            _race_bind,
            [
                {**base, "runtime_agent_id": "agent-race-a"},
                {**base, "runtime_agent_id": "agent-race-b"},
            ],
        )
        winners = [result for result in results if result["status"] == "OK"]
        self.assertEqual(len(winners), 1, results)
        assignment = spawn_driver._load_assignment(first["assignment_id"], self.runtime_root)
        self.assertEqual(assignment["status"], "inflight")
        self.assertEqual(assignment["runtime_agent_id"], winners[0]["runtime_agent_id"])

        third_units = self.write(
            "third-bind-race.json",
            {"work_units": [unit("third", ["third"])]},
        )
        third = spawn_driver.plan(
            "run-bind-race",
            third_units,
            "host-mediated",
            self.runtime_root,
            host_capability="available",
        )["spawn_requests"][0]
        same_thread_payloads = []
        for request in (second, third):
            same_thread_payloads.append(
                {
                    "run_id": "run-bind-race",
                    "spawn_request_id": request["spawn_request_id"],
                    "assignment_id": request["assignment_id"],
                    "work_unit_id": request["work_unit_id"],
                    "runtime_agent_id": "agent-shared",
                    "runtime_root": str(self.runtime_root),
                }
            )
        results = self.race(_race_bind, same_thread_payloads)
        self.assertEqual(len([result for result in results if result["status"] == "OK"]), 1, results)
        assignments = [
            spawn_driver._load_assignment(request["assignment_id"], self.runtime_root)
            for request in (second, third)
        ]
        self.assertEqual(
            len(
                [
                    assignment
                    for assignment in assignments
                    if assignment["status"] == "inflight"
                    and assignment["runtime_agent_id"] == "agent-shared"
                ]
            ),
            1,
        )

    def test_ingest_cas_does_not_overwrite_winning_result(self) -> None:
        work_units = self.write(
            "ingest-race.json",
            {"work_units": [unit("ingest", ["ingest"])]},
        )
        request = spawn_driver.plan(
            "run-ingest-race",
            work_units,
            "host-mediated",
            self.runtime_root,
            host_capability="available",
        )["spawn_requests"][0]
        bound = spawn_driver.bind_assignment(
            "run-ingest-race",
            request["spawn_request_id"],
            request["assignment_id"],
            request["work_unit_id"],
            runtime_agent_id="agent-ingest",
            runtime_root=self.runtime_root,
        )
        self.assertEqual(bound["status"], "OK")

        payloads = []
        for name, status in (("completed", "done"), ("failed", "failed")):
            result_path = self.write(
                f"ingest-{name}.json",
                {
                    "run_id": "run-ingest-race",
                    "spawn_request_id": request["spawn_request_id"],
                    "assignment_id": request["assignment_id"],
                    "work_unit_id": request["work_unit_id"],
                    "runtime_agent_id": "agent-ingest",
                    "spawn_call_id": "",
                    "status": status,
                    "result_reference": f"artifact://ingest/{name}.json",
                    "evidence_links": [f"artifact://ingest/{name}-evidence.json"],
                },
            )
            payloads.append(
                {
                    "run_id": "run-ingest-race",
                    "result_path": str(result_path),
                    "runtime_root": str(self.runtime_root),
                }
            )
        results = self.race(_race_ingest, payloads)
        winners = [result for result in results if result["status"] == "OK"]
        self.assertEqual(len(winners), 1, results)
        assignment = spawn_driver._load_assignment(request["assignment_id"], self.runtime_root)
        self.assertEqual(assignment["status"], winners[0]["worker_status"])
        self.assertEqual(assignment["result_reference"], winners[0]["result_reference"])
        stored = json.loads(assignment["result_json"])
        self.assertEqual(stored["result_reference"], winners[0]["result_reference"])

    def test_reconcile_cas_preserves_one_outcome_and_unknown_state(self) -> None:
        work_units = self.write(
            "reconcile-race.json",
            {"work_units": [unit("reconcile", ["reconcile"])]},
        )
        request = spawn_driver.plan(
            "run-reconcile-race",
            work_units,
            "host-mediated",
            self.runtime_root,
            host_capability="available",
        )["spawn_requests"][0]
        spawn_driver.bind_assignment(
            "run-reconcile-race",
            request["spawn_request_id"],
            request["assignment_id"],
            request["work_unit_id"],
            runtime_agent_id="agent-reconcile",
            runtime_root=self.runtime_root,
        )
        base = {
            "run_id": "run-reconcile-race",
            "spawn_request_id": request["spawn_request_id"],
            "assignment_id": request["assignment_id"],
            "work_unit_id": request["work_unit_id"],
            "runtime_root": str(self.runtime_root),
        }
        results = self.race(
            _race_reconcile,
            [
                {**base, "outcome": "confirmed-not-started"},
                {
                    **base,
                    "outcome": "confirmed-completed",
                    "result_reference": "artifact://reconcile/completed.json",
                },
            ],
        )
        winners = [result for result in results if "assignment_status" in result]
        self.assertEqual(len(winners), 1, results)
        assignment = spawn_driver._load_assignment(request["assignment_id"], self.runtime_root)
        self.assertEqual(assignment["status"], winners[0]["assignment_status"])
        self.assertEqual(assignment["result_reference"], winners[0]["result_reference"])
        if assignment["status"] == "confirmed_not_started":
            self.assertEqual(assignment["runtime_agent_id"], "")
        else:
            self.assertEqual(assignment["runtime_agent_id"], "agent-reconcile")

        unknown_units = self.write(
            "unknown-race.json",
            {"work_units": [unit("unknown", ["unknown"])]},
        )
        unknown_request = spawn_driver.plan(
            "run-reconcile-race",
            unknown_units,
            "host-mediated",
            self.runtime_root,
            host_capability="available",
        )["spawn_requests"][0]
        spawn_driver.bind_assignment(
            "run-reconcile-race",
            unknown_request["spawn_request_id"],
            unknown_request["assignment_id"],
            unknown_request["work_unit_id"],
            runtime_agent_id="agent-unknown",
            runtime_root=self.runtime_root,
        )
        unknown_base = {
            "run_id": "run-reconcile-race",
            "spawn_request_id": unknown_request["spawn_request_id"],
            "assignment_id": unknown_request["assignment_id"],
            "work_unit_id": unknown_request["work_unit_id"],
            "runtime_root": str(self.runtime_root),
            "outcome": "still-unknown",
        }
        results = self.race(_race_reconcile, [unknown_base, unknown_base])
        self.assertEqual(
            len(
                [
                    result
                    for result in results
                    if result.get("assignment_status") == "unknown_outcome"
                ]
            ),
            1,
            results,
        )
        assignment = spawn_driver._load_assignment(
            unknown_request["assignment_id"],
            self.runtime_root,
        )
        self.assertEqual(assignment["status"], "unknown_outcome")
        self.assertEqual(assignment["runtime_agent_id"], "agent-unknown")


if __name__ == "__main__":
    unittest.main()
