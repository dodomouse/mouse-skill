#!/usr/bin/env python3
"""Resolve explicitly selected external method providers under Wuyong gates."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any


METHOD_SKILLS = {
    "brainstorming": "superpowers:brainstorming",
    "planning": "superpowers:writing-plans",
    "executing-plan": "superpowers:subagent-driven-development",
    "tdd": "superpowers:test-driven-development",
    "debugging": "superpowers:systematic-debugging",
    "requesting-review": "superpowers:requesting-code-review",
    "receiving-review": "superpowers:receiving-code-review",
    "verification": "superpowers:verification-before-completion",
    "branch-finishing": "superpowers:finishing-a-development-branch",
    "skill-authoring": "superpowers:writing-skills",
}

NATIVE_MODULES = {
    "brainstorming": "wuyong-vertical-slice-planner",
    "planning": "wuyong-vertical-slice-planner",
    "executing-plan": "wuyong-task-playdown",
    "tdd": "wuyong-tdd-slice",
    "debugging": "wuyong-diagnose-loop",
    "requesting-review": "wuyong-codereview",
    "receiving-review": "wuyong-codereview",
    "verification": "wuyong-verification-orchestrator",
    "branch-finishing": "wuyong-closeout-sync",
    "skill-authoring": "wuyong-skill-auditor",
}

# Backward import compatibility for callers that used the former name.
FALLBACK_MODULES = NATIVE_MODULES

WUYONG_ENVELOPE = {
    "policy_decision_required": True,
    "path_boundary_required": True,
    "test_oracle_required_for_behavior_write": True,
    "runtime_observation_contract_required_for_runtime_claims": True,
    "artifact_root_only_raw_evidence": True,
    "verification_gate_is_completion_authority": True,
    "publish_package_gate_separate": True,
}

ALWAYS_FORBIDDEN = ("commit", "push", "force-push", "write-outside-slice")
CANONICAL_INSTALL_KINDS = {
    "codex-plugin",
    "legacy-official-copy",
    "legacy-official-clone",
}


def _load_provider_trust() -> Any:
    module_path = Path(__file__).resolve().parents[3] / "scripts" / "provider_trust.py"
    module_name = "_wuyong_method_provider_trust"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_path = Path(str(getattr(existing, "__file__", ""))).resolve(strict=False)
        if existing_path == module_path.resolve(strict=False):
            return existing
        raise RuntimeError(f"canonical provider trust module collision: {existing_path}")
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load canonical provider trust module: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


PROVIDER_TRUST = _load_provider_trust()


def _unique(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        item = str(value).strip()
        if item and item not in result:
            result.append(item)
    return result


def _manifest_provider(manifest: dict[str, Any]) -> dict[str, Any]:
    providers = manifest.get("providers") if isinstance(manifest, dict) else None
    if not isinstance(providers, list):
        raise ValueError("manifest providers must be an array")
    matches = [item for item in providers if isinstance(item, dict) and item.get("id") == "superpowers"]
    if len(matches) != 1:
        raise ValueError("manifest must contain exactly one superpowers provider")
    provider = matches[0]
    if provider.get("upgrade_policy") != "never" or provider.get("overwrite_policy") != "never":
        raise ValueError("superpowers manifest must prohibit automatic upgrade and overwrite")
    source = provider.get("source") if isinstance(provider.get("source"), dict) else {}
    identity = provider.get("canonical_identity") if isinstance(provider.get("canonical_identity"), dict) else {}
    audited_versions = {
        "codex-plugin": PROVIDER_TRUST.TRUSTED_SUPERPOWERS_PLUGIN_VERSION,
        "legacy-official-clone": PROVIDER_TRUST.TRUSTED_SUPERPOWERS_LEGACY_VERSION,
        "legacy-official-copy": PROVIDER_TRUST.TRUSTED_SUPERPOWERS_LEGACY_VERSION,
    }
    if (
        provider.get("audited_versions") != audited_versions
        or "audited_version" in provider
        or source.get("git_url") != PROVIDER_TRUST.TRUSTED_SUPERPOWERS_REMOTE
        or source.get("git_commit") != PROVIDER_TRUST.TRUSTED_SUPERPOWERS_COMMIT
        or source.get("plugin_id") != PROVIDER_TRUST.TRUSTED_PLUGIN_ID
        or identity.get("method_skill_sha256") != PROVIDER_TRUST.TRUSTED_SUPERPOWERS_METHOD_SHA256
        or identity.get("plugin_method_skill_sha256") != PROVIDER_TRUST.TRUSTED_SUPERPOWERS_PLUGIN_METHOD_SHA256
    ):
        raise ValueError("superpowers manifest does not match canonical provider trust anchors")
    return provider


def _canonical_digest(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _invocation_id(material: dict[str, Any]) -> str:
    return "mi-" + _canonical_digest(material)[:16]


def _catalog_digest(catalog: list[str]) -> str:
    return _canonical_digest(catalog)


def resolve_method_provider(
    *,
    phase: str,
    explicit_provider: str | None,
    superpowers_enabled: bool = False,
) -> dict[str, Any]:
    """Resolve the default without loading, probing, or invoking a provider."""
    if phase not in METHOD_SKILLS:
        raise ValueError(f"unknown method phase: {phase}")
    selected = explicit_provider == "superpowers" or superpowers_enabled
    return {
        "selection_status": "external-selected" if selected else "native-primary",
        "provider_id": "superpowers" if selected else "native-codex",
        "native_module": NATIVE_MODULES[phase],
        "adapter_required": selected,
        "method_invocation": None,
    }


def build_method_invocation(
    *,
    phase: str,
    provider_observation: dict[str, Any],
    policy_decision: dict[str, Any],
    manifest: dict[str, Any] | None,
    input_ref: str,
    codex_home: Path | str | None = None,
    home: Path | str | None = None,
    provider_required: bool = False,
) -> dict[str, Any]:
    """Build an auditable invocation after Superpowers was explicitly selected."""
    if phase not in METHOD_SKILLS:
        raise ValueError(f"unknown method phase: {phase}")
    if not isinstance(provider_observation, dict) or provider_observation.get("provider_id") != "superpowers":
        raise ValueError("provider_id must be superpowers")
    if manifest is not None:
        _manifest_provider(manifest)
    policy = policy_decision if isinstance(policy_decision, dict) else {}
    policy_decision_id = str(policy.get("decision_id") or "").strip()
    if not policy_decision_id:
        raise ValueError("policy decision_id is required")
    policy_status = str(policy.get("decision") or "").strip().lower().replace("-", "_")
    provider_status = str(provider_observation.get("provider_status") or provider_observation.get("status") or "unknown")
    identity_status = str(provider_observation.get("identity_status") or "unknown")
    raw_catalog = provider_observation.get("host_skill_catalog")
    host_catalog = sorted(_unique([str(item) for item in raw_catalog])) if isinstance(raw_catalog, list) else []
    host_callable = METHOD_SKILLS[phase] in host_catalog
    host_catalog_digest = _catalog_digest(host_catalog)
    version_status = str(provider_observation.get("version_status") or "present-unverified")
    installed_version = str(provider_observation.get("installed_version") or "")
    install_kind = str(provider_observation.get("install_kind") or "")
    expected_version = {
        "codex-plugin": PROVIDER_TRUST.TRUSTED_SUPERPOWERS_PLUGIN_VERSION,
        "legacy-official-clone": PROVIDER_TRUST.TRUSTED_SUPERPOWERS_LEGACY_VERSION,
        "legacy-official-copy": PROVIDER_TRUST.TRUSTED_SUPERPOWERS_LEGACY_VERSION,
    }.get(install_kind, "")
    version_matches = bool(
        version_status == "audited-equal"
        and installed_version == expected_version
        and install_kind in CANONICAL_INSTALL_KINDS
    )
    resolved_codex_home = Path(codex_home) if codex_home is not None else Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))
    resolved_home = Path(home) if home is not None else Path.home()
    canonical_observation: dict[str, Any] | None = None
    canonical_error = ""

    forbidden = _unique([*(str(item) for item in policy.get("forbidden_actions") or []), *ALWAYS_FORBIDDEN])
    effective = [
        str(item)
        for item in policy.get("allowed_actions") or []
        if str(item) and str(item) not in forbidden
    ]
    unavailable_reason = ""
    compatibility_status = "compatible-selected"

    if policy_status != "allow":
        selection = "blocked-by-risk-policy"
        mode = "blocked_by_risk_policy"
        native_status = "not_started"
        unavailable_reason = "policy-decision-precedes-provider-invocation"
        compatibility_status = "policy-not-allow"
    else:
        if identity_status != "verified" or provider_status not in {"present", "installed"}:
            unavailable_reason = f"provider-identity-or-status:{identity_status}:{provider_status}"
            compatibility_status = "provider-unavailable-or-unverified"
        elif not version_matches:
            unavailable_reason = f"provider-version-not-audited:{version_status}"
            compatibility_status = "provider-version-not-audited"
        else:
            try:
                canonical_observation = PROVIDER_TRUST.validate_superpowers_provider_observation(
                    provider_observation,
                    codex_home=resolved_codex_home,
                    home=resolved_home,
                )
            except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
                canonical_error = type(exc).__name__
                unavailable_reason = f"provider-observation-unverified:{canonical_error}"
                compatibility_status = "provider-observation-unverified"
        if canonical_observation is not None and not host_callable:
            canonical_observation = None
            unavailable_reason = "host-catalog-not-callable; filesystem-presence-is-provenance-only"
            compatibility_status = "host-catalog-not-callable"

        if canonical_observation is not None:
            selection = "external-selected"
            mode = "external_selected"
            native_status = "standby"
        elif provider_required:
            selection = "blocked-by-risk-policy"
            mode = "blocked_by_risk_policy"
            native_status = "not_started"
        else:
            selection = "external-unavailable-native-fallback"
            mode = "native_fallback"
            native_status = "ready"

    canonical_install_kind = str(canonical_observation.get("install_kind") or "") if canonical_observation else ""
    canonical_receipt_path = str(canonical_observation.get("receipt_path") or "") if canonical_observation else ""
    canonical_receipt_sha256 = str(canonical_observation.get("receipt_sha256") or "") if canonical_observation else ""
    canonical_observation_sha256 = _canonical_digest(canonical_observation) if canonical_observation else ""
    provider_version = str(canonical_observation.get("version") or "") if canonical_observation else installed_version
    material = {
        "phase": phase,
        "provider_id": "superpowers",
        "provider_skill": METHOD_SKILLS[phase],
        "provider_version": provider_version,
        "provider_observation_sha256": canonical_observation_sha256,
        "decision": selection,
        "input_ref": str(input_ref),
        "policy_decision_id": policy_decision_id,
        "host_catalog_digest": host_catalog_digest,
    }
    return {
        "schema_version": "2.0",
        "method_invocation_id": _invocation_id(material),
        "phase": phase,
        "provider_id": "superpowers",
        "provider_skill": METHOD_SKILLS[phase],
        "provider_version": provider_version,
        "provider_status": provider_status,
        "provider_install_kind": canonical_install_kind,
        "provider_observation_sha256": canonical_observation_sha256,
        "provider_receipt_path": canonical_receipt_path,
        "provider_receipt_sha256": canonical_receipt_sha256,
        "compatibility_status": compatibility_status,
        "decision": selection,
        "provider_selection_status": selection,
        "invocation_mode": mode,
        "invocation_status": "ready_for_host" if selection == "external-selected" else "not_started",
        "input_ref": str(input_ref),
        "policy_decision_id": policy_decision_id,
        "host_catalog_digest": host_catalog_digest,
        "provider_evidence": _unique(
            [
                *(str(item) for item in provider_observation.get("evidence") or []),
                canonical_receipt_path,
                str(canonical_observation.get("root") or "") if canonical_observation else "",
            ]
        ),
        "wuyong_envelope": dict(WUYONG_ENVELOPE),
        "native_fallback": {
            "module": NATIVE_MODULES[phase],
            "reason": unavailable_reason or "native-standby-if-host-invocation-cannot-start",
            "status": native_status,
        },
        "effective_permissions": effective,
        "forbidden_actions": forbidden,
        "execution_claim": "not_executed",
    }


def read_method_invocation(payload: dict[str, Any]) -> dict[str, Any]:
    """Read both legacy v1 and provider-neutral v2 artifacts without rewriting them."""
    result = dict(payload)
    version = str(result.get("schema_version") or "")
    if version == "1.0":
        mapping = {
            "use-provider": "external-selected",
            "use-fallback": "external-unavailable-native-fallback",
            "blocked": "blocked-by-risk-policy",
        }
        result["provider_selection_status"] = mapping.get(str(result.get("decision") or ""), "not-required")
        if "native_fallback" not in result and isinstance(result.get("fallback"), dict):
            result["native_fallback"] = dict(result["fallback"])
    return result


def validate_method_invocation(payload: dict[str, Any], schema_path: Path | str) -> list[str]:
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    version = str(payload.get("schema_version") or "")
    normalized = read_method_invocation(payload)
    problems: list[str] = []
    if version not in {"1.0", "2.0"}:
        problems.append("schema_version must be 1.0 or 2.0")
    required = schema.get("required") or []
    for field in required:
        if field not in normalized:
            problems.append(f"missing required field: {field}")
    allowed = set((schema.get("properties") or {}).keys())
    if schema.get("additionalProperties") is False:
        for field in payload:
            if field not in allowed:
                problems.append(f"unknown field: {field}")
    valid_decisions = {
        "external-selected",
        "external-unavailable-native-fallback",
        "blocked-by-risk-policy",
    }
    if version == "1.0":
        valid_decisions |= {"use-provider", "use-fallback", "blocked"}
    if payload.get("decision") not in valid_decisions:
        problems.append("invalid decision")
    valid_modes = {"external_selected", "native_fallback", "blocked_by_risk_policy"}
    if version == "1.0":
        valid_modes |= {"external_primary", "legacy_fallback", "blocked"}
    if payload.get("invocation_mode") not in valid_modes:
        problems.append("invalid invocation_mode")
    if payload.get("execution_claim") != "not_executed":
        problems.append("adapter cannot claim execution")
    if payload.get("wuyong_envelope") != WUYONG_ENVELOPE:
        problems.append("Wuyong governance envelope mismatch")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, choices=tuple(METHOD_SKILLS))
    parser.add_argument("--provider-observation", required=True)
    parser.add_argument("--host-skill-catalog")
    parser.add_argument("--policy-decision", required=True)
    parser.add_argument("--manifest")
    parser.add_argument("--input-ref", required=True)
    parser.add_argument("--codex-home")
    parser.add_argument("--home")
    parser.add_argument("--schema")
    parser.add_argument("--provider-required", action="store_true")
    args = parser.parse_args()
    observation = json.loads(Path(args.provider_observation).read_text(encoding="utf-8"))
    if args.host_skill_catalog:
        catalog = json.loads(Path(args.host_skill_catalog).read_text(encoding="utf-8"))
        if not isinstance(catalog, list):
            raise ValueError("host skill catalog must be a JSON array")
        observation["host_skill_catalog"] = catalog
    policy = json.loads(Path(args.policy_decision).read_text(encoding="utf-8"))
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8")) if args.manifest else None
    payload = build_method_invocation(
        phase=args.phase,
        provider_observation=observation,
        policy_decision=policy,
        manifest=manifest,
        input_ref=args.input_ref,
        codex_home=args.codex_home,
        home=args.home,
        provider_required=args.provider_required,
    )
    if args.schema:
        problems = validate_method_invocation(payload, args.schema)
        if problems:
            print(json.dumps({"status": "invalid", "problems": problems}, ensure_ascii=False, indent=2))
            return 1
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
