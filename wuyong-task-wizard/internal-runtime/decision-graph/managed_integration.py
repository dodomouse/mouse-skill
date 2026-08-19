#!/usr/bin/env python3
"""Managed Workflow activation and canonical-reference closure adapter.

The module is deliberately thin: it composes existing canonical owners after
their mutations have committed.  It does not own workflow, artifact, business,
policy, or verification state and it is not imported by Direct Execution.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys
from typing import Any, Iterable, Mapping, Sequence


_OWNER_MODULES: dict[str, Any] = {}
_VERIFICATION_RECEIPT_DIRECTORY = "verification-results"
_MAX_VERIFICATION_RECEIPTS_PER_WORKFLOW = 512


def _owner_module(graph: Any, key: str, path: Path) -> Any:
    cached = _OWNER_MODULES.get(key)
    if cached is not None:
        return cached
    original = list(sys.path)
    try:
        sys.path.insert(0, str(path.parent))
        spec = importlib.util.spec_from_file_location(
            f"wuyong_decision_graph_{key}", path
        )
        if spec is None or spec.loader is None:
            raise graph.DecisionGraphError(f"cannot load canonical owner: {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = original
    _OWNER_MODULES[key] = module
    return module


def _require_mapping(graph: Any, value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise graph.DecisionGraphError(f"{label} must be an object")
    return deepcopy(dict(value))


def _require_sequence(graph: Any, value: Any, label: str) -> list[Any]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise graph.DecisionGraphError(f"{label} must be an array")
    return list(value)


def _merge_index(
    graph: Any,
    index: dict[str, dict[str, Any]],
    canonical_id: str,
    fields: Mapping[str, Any],
    label: str,
) -> None:
    candidate = deepcopy(dict(fields))
    existing = index.get(canonical_id)
    if existing is not None and existing != candidate:
        raise graph.DecisionGraphError(
            f"conflicting duplicate {label} canonical identity: {canonical_id}"
        )
    index[canonical_id] = candidate


def _ref_index(refs: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        str(item["canonical_id"]): {
            key: deepcopy(item[key])
            for key in ("sha256", "status", "completion_status", "ref_kind")
            if key in item
        }
        for item in refs
    }


def managed_task_ref(graph: Any, workflow_state: Mapping[str, Any]) -> dict[str, Any]:
    runtime = graph.workflow_runtime()
    workflow_id = runtime.validate_safe_id(
        workflow_state.get("workflow_id"), "workflow_id"
    )
    run_id = runtime.validate_safe_id(workflow_state.get("run_id"), "run_id")
    return graph.validate_canonical_ref(
        "Task",
        {
            "owner": graph.CANONICAL_OWNER["Task"],
            "canonical_id": f"workflow:{workflow_id}:{run_id}",
            "ref_kind": "managed_workflow_task",
        },
    )


def managed_work_unit_ref(
    graph: Any, workflow_state: Mapping[str, Any], work_unit_id: str
) -> dict[str, Any]:
    runtime = graph.workflow_runtime()
    identifier = runtime.validate_safe_id(work_unit_id, "work_unit_id")
    units = {
        runtime.validate_safe_id(item.get("work_unit_id"), "work_unit_id")
        for item in workflow_state.get("work_units", [])
        if isinstance(item, Mapping)
    }
    if identifier not in units:
        raise graph.DecisionGraphError(
            f"canonical_ref_missing: WorkUnit {identifier} does not exist in this workflow"
        )
    task = managed_task_ref(graph, workflow_state)
    return graph.validate_canonical_ref(
        "WorkUnit",
        {
            "owner": graph.CANONICAL_OWNER["WorkUnit"],
            "canonical_id": (
                f"{task['canonical_id']}:work-unit:{identifier}"
            ),
            "ref_kind": "managed_work_unit",
        },
    )


def workflow_indexes(
    graph: Any, workflow_state: Mapping[str, Any]
) -> dict[str, dict[str, dict[str, Any]]]:
    task = managed_task_ref(graph, workflow_state)
    work_units = [
        managed_work_unit_ref(graph, workflow_state, str(item["work_unit_id"]))
        for item in workflow_state.get("work_units", [])
        if isinstance(item, Mapping) and item.get("work_unit_id")
    ]
    return {"Task": _ref_index([task]), "WorkUnit": _ref_index(work_units)}


def _bounded_project_path(
    graph: Any,
    implementation_root: Path,
    value: str | os.PathLike[str],
    label: str,
    *,
    require_file: bool,
) -> Path:
    control = graph.secure_io()
    root = control._canonical_directory(implementation_root, "implementation_root")
    raw = os.fspath(value)
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise graph.DecisionGraphError(f"{label} path must be non-empty")
    if os.path.isabs(raw):
        path = control._canonical_path(raw, label)
    else:
        path = control._canonical_path(
            root.joinpath(*control._relative_parts(raw, label)), label
        )
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise graph.DecisionGraphError(
            f"{label} must be contained by the Managed Workflow implementation_root"
        ) from exc
    if require_file:
        control.read_secure_bytes(path, limit=graph.MAX_STORE_BYTES, label=label)
    else:
        control._canonical_directory(path, label)
    return path


def _parse_owner_yaml(common: Any, text: str, label: str) -> dict[str, Any]:
    lines = common.preprocess_yaml_lines(text)
    if not lines:
        return {}
    value, consumed = common.parse_yaml_block(lines, 0, lines[0][0])
    if consumed != len(lines) or not isinstance(value, dict):
        raise ValueError(f"{label} must contain one YAML object")
    return value


def _business_canonical_id(identity: str, node_type: str, local_id: str) -> str:
    return f"business-map:{identity}:{node_type.casefold()}:{local_id}"


def resolve_business_references(
    graph: Any,
    implementation_root: Path,
    business_map_root: str | os.PathLike[str] | None,
) -> dict[str, dict[str, dict[str, Any]]]:
    if business_map_root is None:
        return {}
    scripts = graph._REPOSITORY_ROOT / "wuyong-business-map" / "scripts"
    bootstrap = _owner_module(
        graph, "business_bootstrap", scripts / "business_kb_bootstrap.py"
    )
    validate = _owner_module(
        graph, "business_validate", scripts / "business_kb_validate.py"
    )
    common = _owner_module(graph, "business_common", scripts / "_business_kb_common.py")
    lifecycle = _owner_module(
        graph, "business_lifecycle", scripts / "business_knowledge_lifecycle.py"
    )
    requested = _bounded_project_path(
        graph,
        implementation_root,
        business_map_root,
        "Business Map root",
        require_file=False,
    )
    resolved, _mode = bootstrap.resolve_target_root(
        implementation_root,
        requested,
        external_root_specified_by_user=True,
    )
    resolved = _bounded_project_path(
        graph,
        implementation_root,
        resolved,
        "Business Map canonical root",
        require_file=False,
    )
    config_path = resolved / "kb-config.yml"
    config_text = graph.secure_io().read_secure_text(
        config_path,
        limit=graph.MAX_STORE_BYTES,
        label="Business Map config",
    )
    config = _parse_owner_yaml(common, config_text, "Business Map config")
    target = config.get("target_kb")
    if not isinstance(target, Mapping):
        raise graph.DecisionGraphError("Business Map config has no target_kb object")

    def configured_path(key: str, default: str, label: str) -> tuple[Path, str]:
        relative = graph._validate_relative_path(target.get(key) or default, label)
        path = resolved.joinpath(*PurePosixPath(relative).parts)
        text = graph.secure_io().read_secure_text(
            path, limit=graph.MAX_STORE_BYTES, label=label
        )
        return path, text

    # Validate every path consumed by the owner validator before calling it;
    # its legacy config helper otherwise accepts absolute/parent traversal.
    path_defaults = {
        "source_registry_path": "sources/source-registry.yml",
        "claim_map_path": "graph/claim-source-map.jsonl",
        "ontology_path": "graph/ontology.yml",
        "nodes_path": "graph/nodes.jsonl",
        "edges_path": "graph/edges.jsonl",
        "graph_manifest_path": "graph/graph-manifest.json",
        "verification_gap_index_path": "index/verification-gaps.md",
        "claim_index_path": "index/claims.md",
        "source_index_path": "index/sources.md",
        "knowledge_index_path": "README.md",
    }
    stable_inputs: dict[str, str] = {"kb-config.yml": config_text}
    for key, default in path_defaults.items():
        _path, content = configured_path(key, default, f"Business Map {key}")
        stable_inputs[key] = content
    source_path, source_text = configured_path(
        "source_registry_path", "sources/source-registry.yml", "Business Map source registry"
    )
    _claim_path, claim_text = configured_path(
        "claim_map_path", "graph/claim-source-map.jsonl", "Business Map claim map"
    )
    validation = validate.validate_kb(resolved)
    if not isinstance(validation, Mapping) or validation.get("status") != "passed":
        raise graph.DecisionGraphError(
            "Business Map canonical validation failed"
        )
    persisted_identity = target.get("identity")
    if not isinstance(persisted_identity, str) or not persisted_identity.strip():
        raise graph.DecisionGraphError(
            "Business Map persisted canonical identity is missing"
        )
    try:
        lifecycle_result = lifecycle.validate_lifecycle(resolved)
    except (OSError, TypeError, ValueError) as exc:
        raise graph.DecisionGraphError(
            f"Business Map lifecycle validation failed: {exc}"
        ) from exc
    if not isinstance(lifecycle_result, Mapping) or lifecycle_result.get(
        "status"
    ) not in {"pass", "passed"}:
        raise graph.DecisionGraphError(
            "Business Map lifecycle validation failed"
        )
    stable_config = graph.secure_io().read_secure_text(
        config_path,
        limit=graph.MAX_STORE_BYTES,
        label="Business Map config stability check",
    )
    if stable_config != stable_inputs["kb-config.yml"]:
        raise graph.DecisionGraphError("Business Map changed during canonical resolution")
    for key, default in path_defaults.items():
        relative = graph._validate_relative_path(target.get(key) or default, key)
        current = graph.secure_io().read_secure_text(
            resolved.joinpath(*PurePosixPath(relative).parts),
            limit=graph.MAX_STORE_BYTES,
            label=f"Business Map {key} stability check",
        )
        if current != stable_inputs[key]:
            raise graph.DecisionGraphError(
                "Business Map changed during canonical resolution"
            )
    parsed_sources = _parse_owner_yaml(common, source_text, str(source_path))
    sources = parsed_sources.get("sources") if isinstance(parsed_sources, Mapping) else None
    if not isinstance(sources, list):
        raise graph.DecisionGraphError("Business Map source registry is invalid")
    claims: list[dict[str, Any]] = []
    for line_number, raw in enumerate(claim_text.splitlines(), 1):
        if not raw.strip():
            continue
        try:
            item = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise graph.DecisionGraphError(
                f"Business Map claim map line {line_number} is invalid"
            ) from exc
        if not isinstance(item, dict):
            raise graph.DecisionGraphError(
                f"Business Map claim map line {line_number} is not an object"
            )
        claims.append(item)
    identity = lifecycle._kb_identity({"config": config}).get("identity")
    if identity != persisted_identity.strip():
        raise graph.DecisionGraphError("Business Map canonical identity is missing")

    indexes: dict[str, dict[str, dict[str, Any]]] = {"Claim": {}, "Source": {}}
    for node_type, rows, key, ref_kind in (
        ("Claim", claims, "claim_id", "business_claim"),
        ("Source", sources, "source_id", "business_source"),
    ):
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            local_id = row.get(key)
            if not isinstance(local_id, str) or not local_id:
                raise graph.DecisionGraphError(
                    f"Business Map {node_type} canonical identity is missing"
                )
            owner_digest = lifecycle.digest(row)
            if not isinstance(owner_digest, str) or not owner_digest.startswith("sha256:"):
                raise graph.DecisionGraphError(
                    f"Business Map {node_type} digest is invalid"
                )
            canonical_id = _business_canonical_id(identity, node_type, local_id)
            _merge_index(
                graph,
                indexes[node_type],
                canonical_id,
                {"sha256": owner_digest[7:], "ref_kind": ref_kind, "local_id": local_id},
                node_type,
            )
    return indexes


def resolve_policy_references(
    graph: Any, decisions: Sequence[Mapping[str, Any]]
) -> dict[str, dict[str, dict[str, Any]]]:
    if not decisions:
        return {}
    tool = _owner_module(
        graph,
        "policy_tool",
        graph._TASK_WIZARD_ROOT
        / "internal-modules"
        / "wuyong-policy-enforcer"
        / "scripts"
        / "tool.py",
    )
    index: dict[str, dict[str, Any]] = {}
    for position, raw in enumerate(decisions):
        receipt = _require_mapping(graph, raw, f"policy_decisions[{position}]")
        graph._require_exact_fields(
            receipt,
            {"request", "decision"},
            {"request", "decision"},
            f"policy_decisions[{position}]",
        )
        request = _require_mapping(
            graph, receipt["request"], f"policy_decisions[{position}].request"
        )
        envelope = _require_mapping(
            graph, receipt["decision"], f"policy_decisions[{position}].decision"
        )
        replayed = tool.decide(request)
        if replayed != envelope:
            raise graph.DecisionGraphError(
                "Policy decision envelope does not match Policy Enforcer evaluation"
            )
        problems = tool.validate_decision_payload(envelope)
        if problems:
            raise graph.DecisionGraphError(
                f"Policy decision envelope is invalid: {problems[0]}"
            )
        details = envelope.get("details")
        if not isinstance(details, Mapping):
            raise graph.DecisionGraphError(
                "Policy decision envelope must contain owner evaluation details"
            )
        if details.get("decision") != envelope.get("decision"):
            raise graph.DecisionGraphError(
                "Policy decision envelope top-level decision does not match owner details"
            )
        for field in (
            "authorization_source",
            "authorization_scope",
            "authorization_instruction_sha256",
        ):
            if field in details and envelope.get(field) != details.get(field):
                raise graph.DecisionGraphError(
                    f"Policy decision envelope {field} does not match owner details"
                )
        digest = graph.sha256_payload(
            {"request": request, "decision": envelope}
        )
        canonical_id = f"policy-decision:{digest}"
        _merge_index(
            graph,
            index,
            canonical_id,
            {"sha256": digest, "ref_kind": "policy_decision_envelope"},
            "Policy",
        )
    return {"Policy": index}


def resolve_artifact_references(
    graph: Any,
    artifact_root: Path,
    manifests: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, dict[str, Any]]]:
    if not manifests:
        return {}
    tool = _owner_module(
        graph,
        "artifact_tool",
        graph._TASK_WIZARD_ROOT
        / "internal-modules"
        / "wuyong-artifact-provenance"
        / "scripts"
        / "tool.py",
    )
    index: dict[str, dict[str, Any]] = {}
    for position, raw in enumerate(manifests):
        manifest = _require_mapping(graph, raw, f"artifact_manifests[{position}]")
        problems = tool.verify_manifest(manifest, artifact_root)
        if problems:
            raise graph.DecisionGraphError(
                f"Artifact Provenance manifest verification failed: {problems[0]}"
            )
        for item in manifest.get("artifacts", []):
            artifact_id = str(item["artifact_id"])
            _merge_index(
                graph,
                index,
                artifact_id,
                {
                    "sha256": str(item["sha256"]),
                    "ref_kind": "artifact_manifest_entry",
                },
                "Artifact",
            )
    return {"Artifact": index}


def _load_artifact_manifests(
    graph: Any,
    artifact_root: Path,
    paths: Sequence[str | os.PathLike[str]],
) -> list[dict[str, Any]]:
    tool = _owner_module(
        graph,
        "artifact_tool",
        graph._TASK_WIZARD_ROOT
        / "internal-modules"
        / "wuyong-artifact-provenance"
        / "scripts"
        / "tool.py",
    )
    manifests: list[dict[str, Any]] = []
    for position, value in enumerate(paths):
        path = _bounded_project_path(
            graph,
            artifact_root,
            value,
            f"Artifact Provenance manifest[{position}]",
            require_file=True,
        )
        manifest = tool.secure_read_json(
            path,
            label=f"Artifact Provenance manifest[{position}]",
            limit=graph.MAX_STORE_BYTES,
        )
        manifests.append(_require_mapping(graph, manifest, f"Artifact manifest[{position}]"))
    return manifests


def _verification_runtime(graph: Any) -> Any:
    return _owner_module(
        graph,
        "verification_runtime",
        graph._TASK_WIZARD_ROOT
        / "internal-runtime"
        / "foundation"
        / "assets"
        / "runtime"
        / "verification_runtime.py",
    )


def _verification_receipt_directory(state: Mapping[str, Any]) -> PurePosixPath:
    return PurePosixPath(
        "runs",
        str(state["run_id"]),
        "workflows",
        str(state["workflow_id"]),
        _VERIFICATION_RECEIPT_DIRECTORY,
    )


def _verification_result_belongs_to_workflow(
    graph: Any, result: Mapping[str, Any], state: Mapping[str, Any]
) -> None:
    context_receipt = _require_mapping(
        graph,
        result.get("verification_context_receipt"),
        "Verification context receipt",
    )
    material = _require_mapping(
        graph, context_receipt.get("material"), "Verification context material"
    )
    subjects = _require_sequence(
        graph, material.get("verification_subjects"), "Verification subjects"
    )
    if not subjects:
        raise graph.DecisionGraphError(
            "Verification result has no Managed Workflow execution subject"
        )
    for position, raw in enumerate(subjects):
        subject = _require_mapping(graph, raw, f"Verification subject[{position}]")
        if subject.get("workflow_id") != state.get("workflow_id") or subject.get(
            "run_id"
        ) != state.get("run_id"):
            raise graph.DecisionGraphError(
                "Verification result belongs to another Managed Workflow"
            )


def _validate_verification_evidence_paths(
    graph: Any,
    gate_result: Mapping[str, Any],
    *,
    artifact_root: Path,
) -> dict[str, str]:
    """Bound every retained evidence read before any Gate replay occurs."""

    context_receipt = _require_mapping(
        graph,
        gate_result.get("verification_context_receipt"),
        "Verification context receipt",
    )
    gate_input = _require_mapping(
        graph, context_receipt.get("gate_input"), "Verification Gate input receipt"
    )
    verified: dict[str, str] = {}
    for position, raw_evidence in enumerate(
        _require_sequence(graph, gate_input.get("evidence"), "Verification evidence")
    ):
        evidence = _require_mapping(
            graph, raw_evidence, f"Verification evidence[{position}]"
        )
        reference = evidence.get("reference")
        if not isinstance(reference, str) or not reference:
            raise graph.DecisionGraphError(
                "Verification evidence has no retained reference"
            )
        evidence_path = _bounded_project_path(
            graph,
            artifact_root,
            reference,
            "Verification evidence",
            require_file=True,
        )
        evidence_bytes = graph.secure_io().read_secure_bytes(
            evidence_path,
            limit=graph.MAX_STORE_BYTES,
            label="Verification evidence digest check",
        )
        if hashlib.sha256(evidence_bytes).hexdigest() != evidence.get("sha256"):
            raise graph.DecisionGraphError(
                "canonical_ref_digest_mismatch: Verification evidence bytes changed"
            )
        verified[reference] = str(evidence["sha256"])
    return verified


def _persist_verification_result_receipt(
    graph: Any,
    result: Mapping[str, Any],
    state: Mapping[str, Any],
) -> tuple[dict[str, Any], str]:
    """Persist a Gate-owned immutable receipt below the current ARTIFACT_ROOT."""

    _verification_result_belongs_to_workflow(graph, result, state)
    gate = _verification_runtime(graph)._load_gate()
    evidence_digests = _validate_verification_evidence_paths(
        graph,
        result,
        artifact_root=Path(str(state["implementation_root"])) / "codex_artifact",
    )
    try:
        receipt = gate.verification_result_receipt(
            result,
            evidence_sha256_resolver=lambda reference: evidence_digests.get(
                reference, ""
            ),
        )
    except (TypeError, ValueError) as exc:
        raise graph.DecisionGraphError(str(exc)) from exc
    problems = gate.validate_verification_result_receipt(
        receipt,
        evidence_sha256_resolver=lambda reference: evidence_digests.get(reference, ""),
    )
    if problems:
        raise graph.DecisionGraphError(
            f"Verification result receipt is invalid: {problems[0]}"
        )
    receipt_digest = str(receipt["receipt_sha256"])
    relative = (_verification_receipt_directory(state) / f"{receipt_digest}.json").as_posix()
    runtime_root = Path(str(state["runtime_root"]))
    payload = (graph.canonical_json(receipt) + "\n").encode("utf-8")
    control = graph.secure_io()
    target = runtime_root.joinpath(*PurePosixPath(relative).parts)
    try:
        existing = control.read_secure_bytes(
            target,
            limit=graph.MAX_STORE_BYTES,
            label="Verification result receipt",
        )
    except control.SecureControlFileError as exc:
        if not isinstance(exc.__cause__, FileNotFoundError):
            raise graph.DecisionGraphError(str(exc)) from exc
        existing = None
    except FileNotFoundError:
        existing = None
    if existing is None:
        try:
            control.atomic_write_secure_bytes(
                runtime_root,
                relative.replace("/", os.sep),
                payload,
                limit=graph.MAX_STORE_BYTES,
                label="Verification result receipt",
                create=True,
                create_parents=True,
            )
        except control.SecureControlFileError as exc:
            # A concurrent identical writer may win the exclusive create.
            try:
                existing = control.read_secure_bytes(
                    target,
                    limit=graph.MAX_STORE_BYTES,
                    label="Verification result receipt",
                )
            except (FileNotFoundError, control.SecureControlFileError):
                raise graph.DecisionGraphError(str(exc)) from exc
            if existing != payload:
                raise graph.DecisionGraphError(
                    "Verification result receipt identity collision"
                ) from exc
    elif existing != payload:
        raise graph.DecisionGraphError("Verification result receipt identity collision")
    return receipt, relative


def _discover_verification_result_receipts(
    graph: Any,
    state: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Discover only the bounded receipt bucket for the current workflow/run."""

    runtime_root = Path(str(state["runtime_root"]))
    relative_directory = _verification_receipt_directory(state)
    bucket = runtime_root.joinpath(*relative_directory.parts)
    try:
        bucket_stat = os.lstat(bucket)
    except FileNotFoundError:
        return [], []
    attributes = getattr(bucket_stat, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    if not stat.S_ISDIR(bucket_stat.st_mode) or (attributes & reparse_flag):
        raise graph.DecisionGraphError(
            "Verification result receipt bucket is not a real directory"
        )
    entries = sorted(bucket.iterdir(), key=lambda item: item.name)
    if len(entries) > _MAX_VERIFICATION_RECEIPTS_PER_WORKFLOW:
        raise graph.DecisionGraphError("Verification result receipt bucket is too large")
    results: list[dict[str, Any]] = []
    links: list[str] = []
    gate = _verification_runtime(graph)._load_gate()
    for entry in entries:
        if not entry.name.endswith(".json") or not graph.DIGEST.fullmatch(
            entry.name[:-5]
        ):
            raise graph.DecisionGraphError(
                f"unexpected Verification result receipt entry: {entry.name}"
            )
        bounded = _bounded_project_path(
            graph,
            runtime_root,
            entry,
            "Verification result receipt",
            require_file=True,
        )
        payload = graph.secure_io().read_secure_bytes(
            bounded,
            limit=graph.MAX_STORE_BYTES,
            label="Verification result receipt",
        )
        try:
            receipt = json.loads(payload.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise graph.DecisionGraphError(
                "Verification result receipt is not valid JSON"
            ) from exc
        raw_result = _require_mapping(
            graph, receipt.get("gate_result"), "Verification Gate result receipt"
        )
        evidence_digests = _validate_verification_evidence_paths(
            graph,
            raw_result,
            artifact_root=Path(str(state["implementation_root"])) / "codex_artifact",
        )
        problems = gate.validate_verification_result_receipt(
            receipt,
            evidence_sha256_resolver=lambda reference: evidence_digests.get(
                reference, ""
            ),
        )
        if problems:
            raise graph.DecisionGraphError(
                f"Verification result receipt is invalid: {problems[0]}"
            )
        if receipt.get("receipt_sha256") != entry.name[:-5]:
            raise graph.DecisionGraphError(
                "Verification result receipt filename digest mismatch"
            )
        result = raw_result
        _verification_result_belongs_to_workflow(graph, result, state)
        results.append(result)
        links.append((relative_directory / entry.name).as_posix())
    return results, links


def resolve_verification_criterion(
    graph: Any,
    result: Mapping[str, Any],
    criterion_id: str,
    *,
    artifact_root: Path,
    expected_status: str = "",
    expected_sha256: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    gate_result = _require_mapping(graph, result, "Verification Gate result")
    context_digest = gate_result.get("verification_context_sha256")
    if not isinstance(context_digest, str) or not graph.DIGEST.fullmatch(context_digest):
        raise graph.DecisionGraphError(
            "Verification Gate result has no canonical verification_context_sha256"
        )
    if gate_result.get("acceptance_mapping_source") != "post_execution_generated":
        raise graph.DecisionGraphError(
            "Verification Gate result is not a post-execution acceptance result"
        )
    completion_status = gate_result.get("completion_decision")
    if completion_status not in graph.VERIFICATION_RESULTS:
        raise graph.DecisionGraphError("Verification completion status is invalid")
    if gate_result.get("verification_status") != completion_status:
        raise graph.DecisionGraphError(
            "canonical_ref_status_mismatch: Verification completion fields disagree"
        )
    if completion_status in {"pass", "partial"} and gate_result.get(
        "evidence_lifecycle"
    ) != "retained":
        raise graph.DecisionGraphError(
            "persistent Verification reference requires retained command evidence"
        )
    runtime = _verification_runtime(graph)
    gate = runtime._load_gate()
    context_receipt = gate_result.get("verification_context_receipt")
    receipt_problems = gate.validate_verification_context_receipt(context_receipt)
    if receipt_problems:
        raise graph.DecisionGraphError(
            f"Verification Gate context receipt is invalid: {receipt_problems[0]}"
        )
    if not isinstance(context_receipt, Mapping) or context_receipt.get(
        "verification_context_sha256"
    ) != context_digest:
        raise graph.DecisionGraphError(
            "canonical_ref_digest_mismatch: Verification context receipt differs from the Gate result"
        )
    gate_input = _require_mapping(
        graph, context_receipt.get("gate_input"), "Verification Gate input receipt"
    )
    evidence_digests = _validate_verification_evidence_paths(
        graph, gate_result, artifact_root=artifact_root
    )
    replay = gate.evaluate_verification_gate(
        deepcopy(gate_input),
        execution_trusted=isinstance(gate_input.get("final_scope_audit"), Mapping),
        evidence_sha256_resolver=lambda reference: evidence_digests.get(reference, ""),
    )
    for field in (
        "verification_context_sha256",
        "acceptance_matrix",
        "command_results",
        "accepted_evidence",
    ):
        if replay.get(field) != gate_result.get(field):
            raise graph.DecisionGraphError(
                f"canonical_ref_status_mismatch: Verification {field} cannot be reproduced"
            )
    if replay.get("completion_decision") != completion_status or replay.get(
        "verification_status"
    ) != completion_status:
        raise graph.DecisionGraphError(
            "canonical_ref_status_mismatch: Verification completion cannot be reproduced"
        )
    try:
        receipt = gate.verification_criterion_receipt(gate_result, criterion_id)
    except (TypeError, ValueError) as exc:
        raise graph.DecisionGraphError(str(exc)) from exc
    status = receipt["criterion_status"]
    receipt_digest = receipt["criterion_result_sha256"]
    reference = graph.validate_canonical_ref(
        "Verification",
        {
            "owner": graph.CANONICAL_OWNER["Verification"],
            "canonical_id": receipt["canonical_id"],
            "sha256": receipt_digest,
            "status": status,
            "completion_status": receipt["completion_status"],
            "ref_kind": "acceptance_criterion",
        },
    )
    if expected_status and expected_status != status:
        raise graph.DecisionGraphError(
            "canonical_ref_status_mismatch: Verification status differs from the Gate result"
        )
    if expected_sha256 and expected_sha256 != receipt_digest:
        raise graph.DecisionGraphError(
            "canonical_ref_digest_mismatch: Verification digest differs from the Gate result"
        )
    return reference, receipt


def resolve_verification_references(
    graph: Any,
    results: Sequence[Mapping[str, Any]],
    *,
    artifact_root: Path,
) -> dict[str, dict[str, dict[str, Any]]]:
    index: dict[str, dict[str, Any]] = {}
    for result in results:
        matrix = result.get("acceptance_matrix", []) if isinstance(result, Mapping) else []
        for row in matrix:
            if not isinstance(row, Mapping) or not row.get("id"):
                continue
            reference, _receipt = resolve_verification_criterion(
                graph, result, str(row["id"]), artifact_root=artifact_root
            )
            _merge_index(
                graph,
                index,
                reference["canonical_id"],
                {
                    "sha256": reference["sha256"],
                    "status": reference["status"],
                    "completion_status": reference["completion_status"],
                    "ref_kind": reference["ref_kind"],
                },
                "Verification",
            )
    return {"Verification": index} if index else {}


def merge_indexes(
    graph: Any, *parts: Mapping[str, Mapping[str, Mapping[str, Any]]]
) -> dict[str, dict[str, dict[str, Any]]]:
    merged: dict[str, dict[str, dict[str, Any]]] = {}
    for part in parts:
        for node_type, entries in part.items():
            target = merged.setdefault(node_type, {})
            for canonical_id, fields in entries.items():
                _merge_index(graph, target, canonical_id, fields, node_type)
    return merged


def validate_canonical_closure(
    graph: Any,
    store: Mapping[str, Any],
    indexes: Mapping[str, Mapping[str, Mapping[str, Any]]],
    *,
    node_ids: set[str] | None = None,
) -> list[dict[str, str]]:
    graph.validate_store(store)
    nodes, _, _ = graph._record_indexes(store)
    issues: list[dict[str, str]] = []
    for node_id in sorted(nodes):
        if node_ids is not None and node_id not in node_ids:
            continue
        node_type = nodes[node_id]["node_type"]
        if node_type == "Decision":
            continue
        if node_type not in indexes:
            issues.append(
                {
                    "code": "canonical_owner_unavailable",
                    "node_id": node_id,
                    "node_type": node_type,
                }
            )
            continue
        reference = nodes[node_id]["canonical_ref"]
        authoritative = indexes[node_type].get(reference["canonical_id"])
        if authoritative is None:
            continue
        for field in ("sha256", "status", "completion_status", "ref_kind"):
            if field in authoritative and field not in reference:
                if (
                    node_type == "Verification"
                    and field == "completion_status"
                    and reference.get("status") in graph.VERIFICATION_RESULTS
                ):
                    # Phase 1 stored only the criterion status.  Treat it as
                    # the historical completion fallback; new owner receipts
                    # always persist both fields.
                    continue
                issues.append(
                    {
                        "code": f"canonical_ref_{field}_missing",
                        "node_id": node_id,
                        "node_type": node_type,
                    }
                )
    reference_issues = graph.validate_canonical_references(store, indexes)
    if node_ids is not None:
        reference_issues = [
            issue for issue in reference_issues if issue.get("node_id") in node_ids
        ]
    issues.extend(reference_issues)
    return sorted(
        issues, key=lambda item: (item["code"], item["node_type"], item["node_id"])
    )


def _new_node_ids(
    graph: Any,
    before: Mapping[str, Any],
    after: Mapping[str, Any],
) -> set[str]:
    """Return only canonical nodes introduced by an append-only mutation.

    Existing immutable nodes were closed when committed.  A later capture or
    reconciliation must not require callers to replay every historical owner
    receipt merely to prove unrelated records again.
    """

    before_nodes, _, _ = graph._record_indexes(before)
    after_nodes, _, _ = graph._record_indexes(after)
    return set(after_nodes).difference(before_nodes)


def _raise_closure_issues(graph: Any, issues: Sequence[Mapping[str, str]]) -> None:
    if not issues:
        return
    first = issues[0]
    raise graph.DecisionGraphError(
        f"{first['code']}: {first['node_type']} {first['node_id']}"
    )


def _refs_from_index(
    graph: Any,
    node_type: str,
    index: Mapping[str, Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    refs: dict[str, dict[str, Any]] = {}
    for canonical_id, fields in index.items():
        ref = {
            "owner": graph.CANONICAL_OWNER[node_type],
            "canonical_id": canonical_id,
            **{
                key: deepcopy(fields[key])
                for key in ("sha256", "status", "completion_status", "ref_kind")
                if key in fields
            },
        }
        refs[canonical_id] = graph.validate_canonical_ref(node_type, ref)
        local_id = fields.get("local_id")
        if isinstance(local_id, str):
            refs[f"local:{local_id}"] = refs[canonical_id]
    return refs


def _capture_basis_refs(
    graph: Any,
    candidate: Mapping[str, Any],
    state: Mapping[str, Any],
    indexes: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> list[dict[str, Any]]:
    basis = _require_sequence(graph, candidate.get("basis"), "managed decision basis")
    if not basis:
        raise graph.DecisionGraphError(
            "managed decision basis must contain at least one canonical fact"
        )
    resolved: list[dict[str, Any]] = []
    for position, raw in enumerate(basis):
        item = _require_mapping(graph, raw, f"basis[{position}]")
        node_type = item.get("node_type")
        if node_type == "Task":
            graph._require_exact_fields(
                item, {"node_type"}, {"node_type"}, f"basis[{position}]"
            )
            reference = managed_task_ref(graph, state)
        elif node_type in {"Claim", "Source"}:
            graph._require_exact_fields(
                item,
                {"node_type", "local_id"},
                {"node_type", "local_id"},
                f"basis[{position}]",
            )
            local_id = item.get("local_id")
            if not isinstance(local_id, str) or not local_id:
                raise graph.DecisionGraphError(
                    f"basis[{position}].local_id must be non-empty text"
                )
            reference = _refs_from_index(
                graph, node_type, indexes.get(node_type, {})
            ).get(f"local:{local_id}")
            if reference is None:
                raise graph.DecisionGraphError(
                    f"canonical_ref_missing: {node_type} {local_id}"
                )
        elif node_type in {"Policy", "Artifact", "Verification"}:
            graph._require_exact_fields(
                item,
                {"node_type", "canonical_id"},
                {"node_type", "canonical_id"},
                f"basis[{position}]",
            )
            canonical_id = item.get("canonical_id")
            if not isinstance(canonical_id, str) or not canonical_id:
                raise graph.DecisionGraphError(
                    f"basis[{position}].canonical_id must be non-empty text"
                )
            reference = _refs_from_index(
                graph, node_type, indexes.get(node_type, {})
            ).get(canonical_id)
            if reference is None:
                raise graph.DecisionGraphError(
                    f"canonical_ref_missing: {node_type} {canonical_id}"
                )
        else:
            raise graph.DecisionGraphError(
                f"basis[{position}] has unsupported node_type: {node_type}"
            )
        resolved.append({"node_type": node_type, "canonical_ref": reference})
    return resolved


def _capture_fields(graph: Any, value: Mapping[str, Any]) -> dict[str, Any]:
    candidate = _require_mapping(graph, value, "managed decision candidate")
    allowed = {
        "decision_key",
        "category",
        "authority",
        "created_at",
        "rationale_summary",
        "basis",
        "outcome",
        "caused_work_units",
        "supersedes",
        "metadata",
    }
    graph._require_exact_fields(
        candidate,
        {
            "decision_key",
            "category",
            "authority",
            "created_at",
            "rationale_summary",
            "basis",
            "outcome",
            "caused_work_units",
        },
        allowed,
        "managed decision candidate",
    )
    # task_ref and owner are intentionally outside the accepted input grammar.
    return candidate


def _canonical_inputs(
    graph: Any,
    state: Mapping[str, Any],
    *,
    business_map_root: str | os.PathLike[str] | None,
    policy_decisions: Sequence[Mapping[str, Any]],
    artifact_manifests: Sequence[Mapping[str, Any]],
    verification_results: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, dict[str, Any]]]:
    implementation_root = Path(str(state["implementation_root"]))
    artifact_root = implementation_root / "codex_artifact"
    return merge_indexes(
        graph,
        graph.build_canonical_indexes(workflow_state=state),
        resolve_business_references(
            graph, implementation_root, business_map_root
        ),
        resolve_policy_references(graph, policy_decisions),
        resolve_artifact_references(graph, artifact_root, artifact_manifests),
        resolve_verification_references(
            graph, verification_results, artifact_root=artifact_root
        ),
    )


def capture_managed_decision(
    graph: Any,
    workflow_state_path: str | os.PathLike[str],
    *,
    expected_revision: int,
    candidate: Mapping[str, Any],
    business_map_root: str | os.PathLike[str] | None = None,
    policy_decisions: Sequence[Mapping[str, Any]] = (),
    artifact_manifest_paths: Sequence[str | os.PathLike[str]] = (),
    verification_results: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    decision = _capture_fields(graph, candidate)
    repository, state = graph.managed_repository(
        workflow_state_path, require_active=True
    )
    if repository.store_path.exists():
        repository.load_store()
    if int(state["revision"]) != expected_revision:
        raise graph.DecisionGraphError(
            f"workflow CAS revision mismatch: expected={expected_revision} actual={state['revision']}"
        )
    indexes = _canonical_inputs(
        graph,
        state,
        business_map_root=business_map_root,
        policy_decisions=policy_decisions,
        artifact_manifests=_load_artifact_manifests(
            graph,
            Path(str(state["implementation_root"])) / "codex_artifact",
            artifact_manifest_paths,
        ),
        verification_results=verification_results,
    )
    basis_refs = _capture_basis_refs(graph, decision, state, indexes)
    work_unit_ids = _require_sequence(
        graph, decision["caused_work_units"], "caused_work_units"
    )
    if not work_unit_ids:
        raise graph.DecisionGraphError(
            "material managed Decision must cause at least one real WorkUnit"
        )
    work_unit_refs = [
        managed_work_unit_ref(graph, state, str(identifier))
        for identifier in work_unit_ids
    ]
    if len({item["canonical_id"] for item in work_unit_refs}) != len(work_unit_refs):
        raise graph.DecisionGraphError("caused_work_units contains a duplicate WorkUnit")
    task_ref = managed_task_ref(graph, state)
    created_at = str(decision["created_at"])

    def mutation(store: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        previous = store
        updated, decision_id = graph.record_decision(
            store,
            decision_key=decision["decision_key"],
            category=decision["category"],
            authority=decision["authority"],
            task_ref=task_ref,
            created_at=created_at,
            rationale_summary=decision["rationale_summary"],
            basis_refs=basis_refs,
            outcome=decision["outcome"],
            supersedes=decision.get("supersedes", []),
            metadata=decision.get("metadata", {}),
        )
        linked: list[str] = []
        for reference in work_unit_refs:
            updated, node_id = graph.register_node(
                updated,
                node_type="WorkUnit",
                canonical_ref=reference,
                created_at=created_at,
            )
            updated, relationship_id = graph.add_relationship(
                updated,
                edge_type="CAUSES",
                source_id=decision_id,
                target_id=node_id,
                created_at=created_at,
            )
            linked.append(relationship_id)
        _raise_closure_issues(
            graph,
            validate_canonical_closure(
                graph,
                updated,
                indexes,
                node_ids=_new_node_ids(graph, previous, updated),
            ),
        )
        return updated, {
            "decision_id": decision_id,
            "task_ref": task_ref,
            "work_unit_refs": work_unit_refs,
            "relationship_ids": sorted(linked),
            "canonical_closure": "valid",
        }

    result = graph._mutate_managed_graph(
        workflow_state_path,
        expected_revision=expected_revision,
        created_at=created_at,
        mutation=mutation,
    )
    result["status"] = "decision_captured"
    return result


def activate_managed_decision_trace(
    graph: Any,
    workflow_state_path: str | os.PathLike[str],
    *,
    material_decision: bool,
    expected_revision: int,
    candidate: Mapping[str, Any] | None = None,
    **canonical_inputs: Any,
) -> dict[str, Any]:
    if material_decision is not True:
        if candidate is not None:
            raise graph.DecisionGraphError(
                "non-material activation must not submit a Decision candidate"
            )
        return {
            "status": "not_activated",
            "reason": "no_material_engineering_decision",
            "runtime_artifacts_created": 0,
        }
    if candidate is None:
        raise graph.DecisionGraphError(
            "material Decision activation requires a candidate"
        )
    return capture_managed_decision(
        graph,
        workflow_state_path,
        expected_revision=expected_revision,
        candidate=candidate,
        **canonical_inputs,
    )


def _manifest_associations(
    graph: Any, state: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, set[str]]]:
    runtime = graph.workflow_runtime()
    runtime_root = Path(str(state["runtime_root"]))
    tool = _owner_module(
        graph,
        "artifact_tool",
        graph._TASK_WIZARD_ROOT
        / "internal-modules"
        / "wuyong-artifact-provenance"
        / "scripts"
        / "tool.py",
    )
    manifests: list[dict[str, Any]] = []
    associations: dict[str, set[str]] = {}
    seen_manifest_digest: set[str] = set()
    for work_unit_id, result_path_value in sorted(
        state.get("results", {}).items()
    ):
        result_path = Path(str(result_path_value))
        result, digest, _raw = runtime.read_json_bound(result_path, runtime_root)
        if digest != state.get("result_sha256", {}).get(work_unit_id):
            raise graph.DecisionGraphError(
                f"Workflow result digest mismatch for {work_unit_id}"
            )
        for link in sorted(set(runtime.string_list(result.get("artifact_links")))):
            candidate = runtime.local_artifact_path(link, runtime_root)
            if candidate is None or candidate.suffix.casefold() != ".json":
                continue
            manifest = tool.secure_read_json(
                candidate,
                label=f"Artifact Provenance manifest for {work_unit_id}",
                limit=graph.MAX_STORE_BYTES,
            )
            if manifest.get("schema_version") != "wuyong-artifact-manifest/v1":
                continue
            manifest_digest = graph.sha256_payload(manifest)
            if manifest_digest not in seen_manifest_digest:
                manifests.append(manifest)
                seen_manifest_digest.add(manifest_digest)
            associations.setdefault(str(work_unit_id), set()).update(
                str(item["artifact_id"])
                for item in manifest.get("artifacts", [])
                if isinstance(item, Mapping) and item.get("artifact_id")
            )
    return manifests, associations


def build_managed_verification_subjects(
    graph: Any,
    workflow_state_path: str | os.PathLike[str],
    *,
    work_unit_ids: Sequence[str],
) -> list[dict[str, Any]]:
    """Derive Gate contract subjects only from current Workflow/Artifact owners."""

    _repository, state = graph.managed_repository(
        workflow_state_path, require_active=True
    )
    requested = [str(item) for item in work_unit_ids]
    if not requested or len(requested) != len(set(requested)):
        raise graph.DecisionGraphError(
            "verification subjects require unique real WorkUnit ids"
        )
    discovered, associations = _manifest_associations(graph, state)
    artifact_index = resolve_artifact_references(
        graph,
        Path(str(state["implementation_root"])) / "codex_artifact",
        discovered,
    ).get("Artifact", {})
    subjects: list[dict[str, Any]] = []
    for work_unit_id in sorted(requested):
        managed_work_unit_ref(graph, state, work_unit_id)
        result_digest = state.get("result_sha256", {}).get(work_unit_id)
        if not isinstance(result_digest, str) or not graph.DIGEST.fullmatch(
            result_digest
        ):
            raise graph.DecisionGraphError(
                f"canonical_ref_missing: WorkUnit {work_unit_id} has no canonical result"
            )
        artifacts: list[dict[str, str]] = []
        for artifact_id in sorted(associations.get(work_unit_id, set())):
            reference = artifact_index.get(artifact_id)
            if reference is None:
                raise graph.DecisionGraphError(
                    f"canonical_ref_missing: Artifact {artifact_id}"
                )
            artifacts.append(
                {"artifact_id": artifact_id, "sha256": str(reference["sha256"])}
            )
        subject: dict[str, Any] = {
            "workflow_id": str(state["workflow_id"]),
            "run_id": str(state["run_id"]),
            "work_unit_id": work_unit_id,
            "result_sha256": result_digest,
            "artifacts": artifacts,
        }
        subject["subject_id"] = "managed-subject:" + graph.sha256_payload(subject)
        subjects.append(subject)
    return subjects


def _node_by_canonical_id(
    graph: Any, store: Mapping[str, Any], node_type: str
) -> dict[str, str]:
    nodes, _, _ = graph._record_indexes(store)
    result: dict[str, str] = {}
    for node_id, record in nodes.items():
        if record["node_type"] != node_type:
            continue
        canonical_id = record["canonical_ref"]["canonical_id"]
        existing = result.get(canonical_id)
        if existing is not None and existing != node_id:
            raise graph.DecisionGraphError(
                f"duplicate {node_type} canonical node: {canonical_id}"
            )
        result[canonical_id] = node_id
    return result


def _register_verification_node(
    graph: Any,
    store: Mapping[str, Any],
    reference: Mapping[str, Any],
    *,
    created_at: str,
) -> tuple[dict[str, Any], str]:
    """Reuse a compatible Phase 1 Verification node or append a Phase 2 node."""

    nodes, _, _ = graph._record_indexes(store)
    canonical_id = str(reference["canonical_id"])
    for node_id, record in nodes.items():
        if record["node_type"] != "Verification":
            continue
        existing = record["canonical_ref"]
        if existing["canonical_id"] != canonical_id:
            continue
        for field in ("owner", "canonical_id", "sha256", "status", "ref_kind"):
            if existing.get(field) != reference.get(field):
                raise graph.DecisionGraphError(
                    f"canonical_ref_{field}_mismatch: Verification {canonical_id}"
                )
        existing_completion = existing.get("completion_status", existing.get("status"))
        if existing_completion != reference.get("completion_status"):
            raise graph.DecisionGraphError(
                f"canonical_ref_completion_status_mismatch: Verification {canonical_id}"
            )
        return deepcopy(dict(store)), node_id
    return graph.register_node(
        store,
        node_type="Verification",
        canonical_ref=reference,
        created_at=created_at,
    )


def _add_relationship_once(
    graph: Any,
    store: Mapping[str, Any],
    *,
    edge_type: str,
    source_id: str,
    target_id: str,
    created_at: str,
) -> tuple[dict[str, Any], str]:
    relationship_id = graph.graph_ir().stable_edge_id(
        str(store["namespace"]), edge_type.casefold(), source_id, target_id
    )
    _nodes, _decisions, relationships = graph._record_indexes(store)
    existing = relationships.get(relationship_id)
    if existing is not None:
        if (
            existing.get("edge_type") != edge_type
            or existing.get("source_id") != source_id
            or existing.get("target_id") != target_id
        ):
            raise graph.DecisionGraphError(
                f"relationship identity conflict: {relationship_id}"
            )
        return deepcopy(dict(store)), relationship_id
    return graph.add_relationship(
        store,
        edge_type=edge_type,
        source_id=source_id,
        target_id=target_id,
        created_at=created_at,
    )


def sync_managed_decision_graph(
    graph: Any,
    workflow_state_path: str | os.PathLike[str],
    *,
    expected_revision: int,
    created_at: str,
    business_map_root: str | os.PathLike[str] | None = None,
    policy_decisions: Sequence[Mapping[str, Any]] = (),
    verification_bindings: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    repository, state = graph.managed_repository(
        workflow_state_path, require_active=True
    )
    if int(state["revision"]) != expected_revision:
        raise graph.DecisionGraphError(
            f"workflow CAS revision mismatch: expected={expected_revision} actual={state['revision']}"
        )
    if not repository.store_path.exists():
        return {
            "status": "not_activated",
            "reason": "no_material_engineering_decision",
            "runtime_artifacts_created": 0,
        }
    repository.load_store()
    discovered, work_unit_artifacts = _manifest_associations(graph, state)
    all_manifests = discovered
    explicit_bindings: list[dict[str, Any]] = []
    expected_by_result_criterion: dict[tuple[str, str], dict[str, Any]] = {}
    explicit_results: dict[str, dict[str, Any]] = {}
    for position, raw in enumerate(verification_bindings):
        binding = _require_mapping(graph, raw, f"verification_bindings[{position}]")
        graph._require_exact_fields(
            binding,
            {"result", "criterion_id"},
            {"result", "criterion_id", "expected_status", "expected_sha256"},
            f"verification_bindings[{position}]",
        )
        gate_result = _require_mapping(
            graph, binding.get("result"), f"verification_bindings[{position}].result"
        )
        criterion_id = str(binding.get("criterion_id") or "")
        if not criterion_id:
            raise graph.DecisionGraphError(
                f"verification_bindings[{position}].criterion_id is required"
            )
        result_key = graph.sha256_payload(gate_result)
        key = (result_key, criterion_id)
        normalized = {
            "result": gate_result,
            "criterion_id": criterion_id,
            **{
                field: str(binding[field])
                for field in ("expected_status", "expected_sha256")
                if binding.get(field)
            },
        }
        existing = expected_by_result_criterion.get(key)
        if existing is not None and existing != normalized:
            raise graph.DecisionGraphError(
                "conflicting duplicate Verification binding"
            )
        expected_by_result_criterion[key] = normalized
        explicit_bindings.append(normalized)
        explicit_results[result_key] = gate_result
    discovered_results, discovered_receipt_links = (
        _discover_verification_result_receipts(graph, state)
    )
    verification_results: dict[str, dict[str, Any]] = {
        graph.sha256_payload(result): result for result in discovered_results
    }
    verification_results.update(explicit_results)
    effective_bindings: list[dict[str, Any]] = []
    observed_explicit: set[tuple[str, str]] = set()
    for result_key, gate_result in sorted(verification_results.items()):
        for row in gate_result.get("acceptance_matrix", []):
            if not isinstance(row, Mapping) or not row.get("id"):
                continue
            criterion_id = str(row["id"])
            key = (result_key, criterion_id)
            effective_bindings.append(
                expected_by_result_criterion.get(
                    key,
                    {"result": gate_result, "criterion_id": criterion_id},
                )
            )
            if key in expected_by_result_criterion:
                observed_explicit.add(key)
    missing_explicit = sorted(set(expected_by_result_criterion).difference(observed_explicit))
    if missing_explicit:
        raise graph.DecisionGraphError(
            f"Gate acceptance criterion is missing: {missing_explicit[0][1]}"
        )
    indexes = _canonical_inputs(
        graph,
        state,
        business_map_root=business_map_root,
        policy_decisions=policy_decisions,
        artifact_manifests=all_manifests,
        verification_results=list(verification_results.values()),
    )
    artifact_refs = _refs_from_index(
        graph, "Artifact", indexes.get("Artifact", {})
    )
    task_work_units = {
        str(item["work_unit_id"]): managed_work_unit_ref(
            graph, state, str(item["work_unit_id"])
        )
        for item in state.get("work_units", [])
        if isinstance(item, Mapping) and item.get("work_unit_id")
    }

    def mutation(store: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        previous = store
        updated = store
        work_unit_nodes = _node_by_canonical_id(graph, updated, "WorkUnit")
        produced: list[str] = []
        verified: list[str] = []
        for work_unit_id, artifact_ids in sorted(work_unit_artifacts.items()):
            work_ref = task_work_units.get(work_unit_id)
            if work_ref is None:
                raise graph.DecisionGraphError(
                    f"canonical_ref_missing: WorkUnit {work_unit_id}"
                )
            work_node = work_unit_nodes.get(work_ref["canonical_id"])
            if work_node is None:
                # An active graph records only execution caused by a Decision.
                continue
            for artifact_id in sorted(artifact_ids):
                reference = artifact_refs.get(artifact_id)
                if reference is None:
                    raise graph.DecisionGraphError(
                        f"canonical_ref_missing: Artifact {artifact_id}"
                    )
                updated, artifact_node = graph.register_node(
                    updated,
                    node_type="Artifact",
                    canonical_ref=reference,
                    created_at=created_at,
                )
                updated, relationship_id = _add_relationship_once(
                    graph,
                    updated,
                    edge_type="PRODUCED",
                    source_id=work_node,
                    target_id=artifact_node,
                    created_at=created_at,
                )
                produced.append(relationship_id)
        artifact_nodes = _node_by_canonical_id(graph, updated, "Artifact")
        work_unit_nodes = _node_by_canonical_id(graph, updated, "WorkUnit")
        for position, raw in enumerate(effective_bindings):
            binding = _require_mapping(
                graph, raw, f"effective_verification_bindings[{position}]"
            )
            graph._require_exact_fields(
                binding,
                {"result", "criterion_id"},
                {
                    "result",
                    "criterion_id",
                    "expected_status",
                    "expected_sha256",
                },
                f"effective_verification_bindings[{position}]",
            )
            reference, verification_receipt = resolve_verification_criterion(
                graph,
                binding["result"],
                str(binding["criterion_id"]),
                artifact_root=Path(str(state["implementation_root"]))
                / "codex_artifact",
                expected_status=str(binding.get("expected_status") or ""),
                expected_sha256=str(binding.get("expected_sha256") or ""),
            )
            updated, verification_node = _register_verification_node(
                graph,
                updated,
                reference,
                created_at=created_at,
            )
            subjects = _require_sequence(
                graph,
                verification_receipt.get("subjects"),
                "Verification criterion subjects",
            )
            if not subjects:
                raise graph.DecisionGraphError(
                    "Verification criterion has no canonical execution subject"
                )
            targets: list[str] = []
            for subject_position, raw_subject in enumerate(subjects):
                subject = _require_mapping(
                    graph,
                    raw_subject,
                    f"Verification subject[{subject_position}]",
                )
                if subject.get("workflow_id") != state.get("workflow_id") or subject.get(
                    "run_id"
                ) != state.get("run_id"):
                    raise graph.DecisionGraphError(
                        "canonical_ref_missing: Verification subject belongs to another workflow"
                    )
                work_unit_id = str(subject.get("work_unit_id") or "")
                work_ref = task_work_units.get(work_unit_id)
                if work_ref is None or subject.get("result_sha256") != state.get(
                    "result_sha256", {}
                ).get(work_unit_id):
                    raise graph.DecisionGraphError(
                        f"canonical_ref_digest_mismatch: WorkUnit {work_unit_id} result"
                    )
                work_target = work_unit_nodes.get(work_ref["canonical_id"])
                if work_target is None:
                    raise graph.DecisionGraphError(
                        f"canonical_ref_missing: WorkUnit {work_unit_id}"
                    )
                subject_artifacts = _require_sequence(
                    graph,
                    subject.get("artifacts"),
                    f"Verification subject[{subject_position}].artifacts",
                )
                if not subject_artifacts:
                    targets.append(work_target)
                    continue
                for raw_artifact in subject_artifacts:
                    artifact = _require_mapping(
                        graph, raw_artifact, "Verification subject Artifact"
                    )
                    artifact_id = str(artifact.get("artifact_id") or "")
                    reference_value = artifact_refs.get(artifact_id)
                    if artifact_id not in work_unit_artifacts.get(work_unit_id, set()):
                        raise graph.DecisionGraphError(
                            f"Verification Artifact {artifact_id} is not produced by its subject WorkUnit"
                        )
                    if reference_value is None or artifact.get("sha256") != reference_value.get(
                        "sha256"
                    ):
                        raise graph.DecisionGraphError(
                            f"canonical_ref_digest_mismatch: Artifact {artifact_id}"
                        )
                    artifact_target = artifact_nodes.get(artifact_id)
                    if artifact_target is None:
                        raise graph.DecisionGraphError(
                            f"canonical_ref_missing: Artifact {artifact_id}"
                        )
                    targets.append(artifact_target)
            if not targets:
                raise graph.DecisionGraphError(
                    "Verification criterion resolved no canonical graph targets"
                )
            for target in sorted(set(targets)):
                if target is None:
                    raise graph.DecisionGraphError(
                        "canonical_ref_missing: Verification target"
                    )
                updated, relationship_id = _add_relationship_once(
                    graph,
                    updated,
                    edge_type="VERIFIED_BY",
                    source_id=target,
                    target_id=verification_node,
                    created_at=created_at,
                )
                verified.append(relationship_id)
        _raise_closure_issues(
            graph,
            validate_canonical_closure(
                graph,
                updated,
                indexes,
                node_ids=_new_node_ids(graph, previous, updated),
            ),
        )
        return updated, {
            "produced_relationship_ids": sorted(set(produced)),
            "verified_relationship_ids": sorted(set(verified)),
            "canonical_closure": "valid",
        }

    # Prove the complete owner/subject closure before an immutable receipt is
    # written.  A crash after the receipt write is recoverable by discovery;
    # a semantically invalid result never becomes a discoverable orphan.
    mutation(repository.load_store())
    def prepare_receipt_links(locked_state: Mapping[str, Any]) -> list[str]:
        receipt_links = set(discovered_receipt_links)
        for gate_result in explicit_results.values():
            _receipt, receipt_link = _persist_verification_result_receipt(
                graph, gate_result, locked_state
            )
            receipt_links.add(receipt_link)
        return sorted(receipt_links)

    result = graph._mutate_managed_graph(
        workflow_state_path,
        expected_revision=expected_revision,
        created_at=created_at,
        mutation=mutation,
        prepare_artifact_links=prepare_receipt_links,
    )
    result["status"] = (
        "decision_graph_synchronized"
        if result.get("status") != "unchanged"
        else "decision_graph_already_synchronized"
    )
    return result


def validate_managed_graph(
    graph: Any,
    workflow_state_path: str | os.PathLike[str],
    *,
    business_map_root: str | os.PathLike[str] | None = None,
    policy_decisions: Sequence[Mapping[str, Any]] = (),
    artifact_manifest_paths: Sequence[str | os.PathLike[str]] = (),
    verification_results: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    repository, state = graph.managed_repository(
        workflow_state_path, require_active=False
    )
    store = repository.load_store()
    projection = repository.load_projection(store, rebuild_if_needed=False)
    graph.validate_projection(projection, store)
    discovered, _associations = _manifest_associations(graph, state)
    discovered_verification, _receipt_links = _discover_verification_result_receipts(
        graph, state
    )
    all_verification_results: dict[str, Mapping[str, Any]] = {
        graph.sha256_payload(result): result for result in discovered_verification
    }
    for result in verification_results:
        normalized = _require_mapping(graph, result, "Verification Gate result")
        all_verification_results[graph.sha256_payload(normalized)] = normalized
    indexes = _canonical_inputs(
        graph,
        state,
        business_map_root=business_map_root,
        policy_decisions=policy_decisions,
        artifact_manifests=[
            *_load_artifact_manifests(
                graph,
                Path(str(state["implementation_root"])) / "codex_artifact",
                artifact_manifest_paths,
            ),
            *discovered,
        ],
        verification_results=list(all_verification_results.values()),
    )
    issues = validate_canonical_closure(graph, store, indexes)
    _raise_closure_issues(graph, issues)
    return {
        "status": "valid",
        "structural_validity": "valid",
        "canonical_closure": "valid",
        "store_digest": store["store_digest"],
        "projection_digest": projection["projection_digest"],
    }


__all__ = [
    "activate_managed_decision_trace",
    "build_managed_verification_subjects",
    "capture_managed_decision",
    "managed_task_ref",
    "managed_work_unit_ref",
    "merge_indexes",
    "resolve_artifact_references",
    "resolve_business_references",
    "resolve_policy_references",
    "resolve_verification_criterion",
    "resolve_verification_references",
    "sync_managed_decision_graph",
    "validate_canonical_closure",
    "validate_managed_graph",
    "workflow_indexes",
]
