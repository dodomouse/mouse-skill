#!/usr/bin/env python3
"""Deterministic boundary tests for the stdout-only Agent Context runtime."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any
from unittest.mock import patch

from jsonschema import Draft202012Validator


SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import agent_context as context  # noqa: E402


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def inventory(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        result[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def validate_pack(value: dict[str, Any]) -> None:
    schema = json.loads(
        (SCRIPT_DIR / "agent-context-pack-v1.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator(schema).validate(value)
    check(value["budget"]["estimated_tokens"] == context.estimate_tokens(value), "token estimate parity drifted")
    if value["task"]["role"] == "helper" and value["execution_status"] == "pass":
        check(bool(value["task"]["assignment_id"]), "helper assignment binding missing")
        check(bool(value["task"]["agent_identity_ref"]), "helper identity binding missing")


def synthetic_project(root: Path) -> dict[str, int]:
    graph = {
        "元数据": {
            "coverage_status": "full",
            "full_build_completed": True,
            "source_fingerprint": "fixture-current",
        },
        "证据": [
            {
                "编号": f"evidence-{index}",
                "类型": "静态扫描",
                "来源": f"src/payment/service_{index}.py",
                "摘要": "raw evidence summary must not enter Agent context",
            }
            for index in range(120)
        ],
        "节点": [
            {
                "编号": f"payment-node-{index:03d}",
                "类型": "服务方法",
                "名称": (
                    "Payment token=SYNTHETIC_SECRET_123456"
                    if index == 0 else f"PaymentConfirmationHandler{index}"
                ),
                "路径或定位符": f"src/payment/service_{index}.py:confirm_payment",
                "置信度": "可能",
                "证据编号": f"evidence-{index}",
                "raw_secret": "must-not-be-copied",
            }
            for index in range(120)
        ],
        "边": [
            {
                "编号": f"payment-edge-{index:03d}",
                "起点节点": f"payment-node-{index:03d}",
                "终点节点": f"payment-node-{index + 1:03d}",
                "类型": "调用",
                "置信度": "可能",
                "证据编号": f"evidence-{index}",
            }
            for index in range(119)
        ],
    }
    graph_path = root / ".code-map" / "code-map.json"
    write_json(graph_path, graph)
    write_json(
        root / ".code-map" / "index" / "manifest.json",
        {
            "schema_version": "wuyong-code-map-artifact-manifest/v1",
            "generator": "wuyong-code-map/project-scan",
            "artifacts": [
                {
                    "path": "code-map.json",
                    "sha256": hashlib.sha256(graph_path.read_bytes()).hexdigest(),
                    "bytes": graph_path.stat().st_size,
                }
            ],
        },
    )
    write_json(
        root / ".code-map" / "review" / "freshness.json",
        {
            "status": "fresh",
            "graph_fingerprint": "fixture-current",
            "current_fingerprint": "fixture-current",
        },
    )

    business_root = root / ".business-map"
    business_root.mkdir(parents=True)
    (business_root / "kb-config.yml").write_text("schema_version: fixture\n", encoding="utf-8")
    projection = "\n".join(
        [
            "<!-- GENERATED PROJECTION. DO NOT EDIT.",
            "SOURCE OF TRUTH: Business Map",
            "owner: wuyong-business-map/context-projection",
            "projection_schema: wuyong-business-context-projection/v1",
            f"source_digest: {digest('business-map-fixture')}",
            "-->",
            "",
            "# Core Entities",
            "",
        ]
        + [
            f"- `BUS-PAYMENT-{index:03d}`: `Payment Confirmation Rule {index}` (`BusinessRule`)"
            for index in range(80)
        ]
        + ["", "# Core Relationships", ""]
        + [
            f"- `Payment Confirmation Rule {index}` —`depends_on`→ `Payment Ledger {index}` (`REL-{index:03d}`)"
            for index in range(80)
        ]
    ) + "\n"
    projection_path = business_root / "projections" / "CONTEXT.md"
    projection_path.parent.mkdir(parents=True)
    projection_path.write_text(projection, encoding="utf-8")

    knowledge_root = root / "business-knowledge"
    write_json(
        knowledge_root / "manifest.json",
        {
            "owner": "wuyong-business-knowledge",
            "schema_version": "wuyong-business-knowledge/v1",
            "business_map_digest": digest("business-map-fixture"),
        },
    )
    entries = []
    for index in range(60):
        claim = {
            "claim_id": f"claim-payment-{index:03d}",
            "statement": (
                f"Payment confirmation {index} must preserve idempotency and timeout recovery. "
                "This deliberately long fixture sentence verifies deterministic token slicing."
            ),
            "verification_status": "verified",
            "source_ids": [f"source-{index:03d}"],
            "authority": "normative",
        }
        entries.append(
            {
                "topic_id": f"topic-payment-{index:03d}",
                "title": f"Payment Confirmation Standard {index}",
                "entity": [f"BUS-PAYMENT-{index:03d}"],
                "business_map_refs": [f"BUS-PAYMENT-{index:03d}"],
                "review_ready": True,
                "business_rules": [claim],
                "invariants": [],
                "failure_modes": [],
                "edge_cases": [],
                "compatibility": [],
                "acceptance_rules": [],
                "critical_gaps": [],
            }
        )
    pack = {
        "schema_version": "wuyong-business-knowledge/v1",
        "snapshot": {
            "fact_digest": digest("business-knowledge-facts"),
            "manifest_digest": digest("business-knowledge-manifest"),
            "business_map_snapshot_digest": digest("business-map-fixture"),
        },
        "entries": entries,
    }
    write_json(knowledge_root / "review" / "review-pack.json", pack)
    full_tokens = context.estimate_tokens(
        {
            "code_map": graph,
            "business_map_context": projection,
            "business_knowledge_review_pack": pack,
        }
    )
    return {"full_input_tokens_estimate": full_tokens}


def run_selftest() -> dict[str, Any]:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="agent-context-selftest-") as temporary:
        root = Path(temporary) / "project"
        root.mkdir()
        # The runtime checks validator paths before calling the mocked runner.
        # Keep both the available and missing cases independent of sibling installs.
        skills = Path(temporary) / "skills"
        checker = skills / "wuyong-business-map" / "scripts" / "business_context_projection.py"
        validator = skills / "wuyong-business-knowledge" / "scripts" / "business_knowledge.py"
        for script in (checker, validator):
            script.parent.mkdir(parents=True)
            script.touch()
        metrics = synthetic_project(root)
        before = inventory(root)

        def ready_validator(command: list[str] | tuple[str, ...], *, cwd: Path):
            rendered = " ".join(command)
            if "business_context_projection.py" in rendered:
                return 0, {
                    "status": "passed",
                    "stale": False,
                    "output": str(root.resolve() / ".business-map" / "projections" / "CONTEXT.md"),
                }
            if "business_knowledge.py" in rendered:
                return 0, {"status": "pass"}
            raise AssertionError(f"unexpected validator command: {command}")

        with patch.object(context, "skills_root", return_value=skills), \
                patch.object(context, "_run_json", ready_validator):
            kwargs = {
                "project_root": root,
                "task": "Review Payment Confirmation timeout business rules and protocol",
                "requested_sources": ("code-map", "business-map", "business-knowledge"),
                "selectors": ("Payment Confirmation",),
                "max_tokens": 1000,
                "role": "main",
            }
            first = context.build_pack(**kwargs)
            second = context.build_pack(**kwargs)
            validate_pack(first)
            validate_pack(second)
            check({item["kind"]: item["status"] for item in first["sources"]} == {
                "code_map": "ready", "business_map": "ready", "business_knowledge": "ready",
            }, "expected current projections from all three sources")
            check(stable_json(first) == stable_json(second), "same input did not produce byte-stable output")
            check(first["budget"]["estimated_tokens"] <= 1000, "context exceeded main token budget")
            check(first["budget"]["exhausted"] is True, "large fixture did not record truncation")
            check(
                first["budget"]["estimated_tokens"] < metrics["full_input_tokens_estimate"],
                "bounded context was not smaller than full three-source input",
            )
            rendered = stable_json(first)
            check(kwargs["task"] not in rendered, "full instruction leaked into context pack")
            check("raw evidence summary" not in rendered, "raw evidence leaked into context pack")
            check("must-not-be-copied" not in rendered, "unknown graph properties leaked")
            check("SYNTHETIC_SECRET_123456" not in rendered, "recognized graph field leaked a secret")
            check(all(source["query"]["shown"] <= source["query"]["total"] for source in first["sources"]), "shown/total invalid")
            code_map = next(item for item in first["sources"] if item["kind"] == "code_map")
            check(code_map["status"] == "ready", "current .code-map/code-map.json was not consumed")
            check(code_map["query"]["total"] > 0, "Code Map query branch was not exercised")
            check(code_map["pointers"][0] == ".code-map/code-map.json", "current Code Map path was not preferred")
            cases.append("three-source-bounded-stable-reduction")

            helper = context.build_pack(
                project_root=root,
                task="Inspect PaymentConfirmationHandler1",
                requested_sources=("code-map",),
                selectors=("PaymentConfirmationHandler1", "api_key=SYNTHETIC_SELECTOR_SECRET"),
                max_tokens=context.HELPER_MAX_TOKENS,
                role="helper",
                assignment_id="assignment-payment-review",
                agent_identity_ref="/root/payment-reviewer",
            )
            check(helper["budget"]["max_tokens"] == 500, "helper default budget contract drifted")
            check(helper["budget"]["estimated_tokens"] <= 500, "helper context exceeded budget")
            check(helper["task"]["role"] == "helper", "helper role missing")
            check("synthetic_selector_secret" not in stable_json(helper).casefold(), "helper selector secret leaked")
            check(helper["task"]["selector_digest"].startswith("sha256:"), "selector digest missing")
            validate_pack(helper)
            cases.append("helper-bound-500-token-budget")

            context._run_json = lambda command, *, cwd: (
                (1, {
                    "status": "failed",
                    "stale": True,
                    "reason": "stale_source",
                    "output": str(root.resolve() / ".business-map" / "projections" / "CONTEXT.md"),
                })
                if "business_context_projection.py" in " ".join(command)
                else (2, {"status": "blocked"})
            )
            stale = context.build_pack(
                project_root=root,
                task="Review Payment Confirmation business rules",
                requested_sources=("business-map", "business-knowledge"),
                selectors=("Payment Confirmation",),
                max_tokens=1000,
            )
            business = next(item for item in stale["sources"] if item["kind"] == "business_map")
            knowledge = next(item for item in stale["sources"] if item["kind"] == "business_knowledge")
            validate_pack(stale)
            check(business["status"] == "stale" and not business["items"], "stale Business Map facts were emitted")
            check(business["query"]["zero_reason"] == "stale", "stale zero reason missing")
            check(knowledge["status"] == "stale" and not knowledge["items"], "stale Business Knowledge facts were emitted")
            cases.append("stale-sources-withheld")

            checker.unlink()
            missing = context.build_pack(project_root=root, task=kwargs["task"],
                                         requested_sources=("business-map",),
                                         selectors=kwargs["selectors"])
            validate_pack(missing)
            source, = missing["sources"]
            check(source["status"] == "invalid" and not source["items"]
                  and "business_map_projection_checker_missing" in source["gaps"],
                  "missing checker must withhold facts and report the missing dependency")
            cases.append("missing-business-checker-withheld")

        after = inventory(root)
        check(before == after, "Agent context query wrote or changed project files")
        check(not (root / "codex_context").exists(), "Agent context created codex_context")
        check(not (root / "codex_artifact").exists(), "Agent context created codex_artifact")
        cases.append("query-zero-write")

    with tempfile.TemporaryDirectory(prefix="agent-context-missing-") as temporary:
        root = Path(temporary)
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_DIR / "agent_context.py"),
                "--project-root",
                str(root),
                "--task",
                "fix PaymentService bug",
                "--role",
                "helper",
                "--source",
                "code-map",
                "--selector",
                "PaymentService",
                "--assignment-id",
                "assignment-missing-map",
                "--agent-identity-ref",
                "/root/missing-map-helper",
                "--format",
                "json",
            ],
            cwd=str(root),
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        check(completed.returncode == 0, completed.stderr)
        missing = json.loads(completed.stdout)
        validate_pack(missing)
        check(completed.stderr == "", "stdout-only query wrote stderr")
        check(missing["context_status"] == "none", "missing Map context was not honest")
        check(missing["budget"]["max_tokens"] == 500, "CLI helper default is not 500")
        check(math.ceil(len(completed.stdout) / 4) <= 500, "actual CLI envelope exceeded helper budget")
        check(inventory(root) == {}, "missing-source query created files")
        cases.append("missing-map-stdout-only")

        blocked = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_DIR / "agent_context.py"),
                "--project-root",
                str(root),
                "--task",
                "fix PaymentService bug",
                "--max-tokens",
                "10",
            ],
            cwd=str(root),
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        check(blocked.returncode == 2, "invalid budget did not block")
        check(blocked.stderr == "", "blocked query wrote stderr")
        blocked_pack = json.loads(blocked.stdout)
        validate_pack(blocked_pack)
        check(blocked_pack["execution_status"] == "blocked", "blocked envelope status drifted")
        check("reason" not in blocked_pack, "non-schema reason leaked into blocked envelope")
        check(inventory(root) == {}, "blocked query created files")
        cases.append("schema-valid-blocked-envelope")

        invalid_arguments = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_DIR / "agent_context.py"),
                "--project-root", str(root),
                "--task", "fix PaymentService bug",
                "--source", "invalid-source",
            ],
            cwd=str(root), text=True, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
        check(invalid_arguments.returncode == 2, "invalid arguments did not block")
        check(invalid_arguments.stderr == "", "invalid arguments leaked usage to stderr")
        validate_pack(json.loads(invalid_arguments.stdout))
        cases.append("invalid-arguments-schema-envelope")

    with tempfile.TemporaryDirectory(prefix="agent-context-freshness-") as temporary:
        root = Path(temporary)
        synthetic_project(root)
        freshness_path = root / ".code-map" / "review" / "freshness.json"
        write_json(
            freshness_path,
            {
                "status": "fresh",
                "graph_fingerprint": "unrelated-sidecar",
                "current_fingerprint": "unrelated-sidecar",
            },
        )
        mismatched = context.build_pack(
            project_root=root,
            task="fix Payment bug",
            requested_sources=("code-map",),
            selectors=("Payment",),
            max_tokens=1000,
        )
        mismatched_source = mismatched["sources"][0]
        check(mismatched_source["status"] == "stale", "unbound Code Map sidecar was trusted")
        check(
            "code_map_freshness_graph_binding_mismatch" in mismatched_source["gaps"],
            "Code Map graph/sidecar mismatch gap missing",
        )
        cases.append("code-map-sidecar-bound-to-graph")

        manifest_path = root / ".code-map" / "index" / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["artifacts"][0]["sha256"] = "0" * 64
        write_json(manifest_path, manifest)
        digest_mismatch = context.build_pack(
            project_root=root,
            task="fix Payment bug",
            requested_sources=("code-map",),
            selectors=("Payment",),
            max_tokens=1000,
        )
        digest_source = digest_mismatch["sources"][0]
        check(digest_source["status"] == "partial", "Code Map digest mismatch was trusted")
        check(
            "code_map_artifact_digest_mismatch" in digest_source["gaps"],
            "Code Map digest mismatch gap missing",
        )
        cases.append("code-map-artifact-digest-bound")

    result = {
        "status": "pass",
        "cases": cases,
        "token_reduction_evidence": {
            **metrics,
            "slice_tokens_estimate": first["budget"]["estimated_tokens"],
            "budget_tokens": first["budget"]["max_tokens"],
            "slice_smaller_than_full_input": (
                first["budget"]["estimated_tokens"]
                < metrics["full_input_tokens_estimate"]
            ),
            "stable_same_input": stable_json(first) == stable_json(second),
        },
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return result


if __name__ == "__main__":
    run_selftest()
