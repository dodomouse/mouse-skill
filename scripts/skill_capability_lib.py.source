#!/usr/bin/env python3

"""Shared helpers for Wuyong skill capability metadata tooling."""



from __future__ import annotations



import json

import re

import hashlib

import copy

import subprocess

import shutil

from datetime import datetime, timezone

from pathlib import Path

from typing import Any
from aiskill_core.skill_registry import SkillRegistry, load_version_registry_document
from aiskill_core.validation import extract_frontmatter as shared_extract_frontmatter
from wuyong_skill_sets import INTERNAL_MODULES





ROOT = Path(__file__).resolve().parent.parent

VERSION_REGISTRY = "wuyong-skill-versions.md"

CAPABILITY_FILENAME = "skill.capability.json"

CAPABILITY_REGISTRY = "registry/wuyong-skill-capabilities.json"

CAPABILITY_SCHEMA = "schemas/wuyong-skill-capability.schema.json"

CURRENT_SCHEMA_VERSION = "1.2"
SUPPORTED_SCHEMA_VERSIONS = {"1.0", "1.1", CURRENT_SCHEMA_VERSION}
SCHEMA_VERSION = CURRENT_SCHEMA_VERSION

PUBLIC_ENTRY = "wuyong-task-wizard"

DISCOVERABLE_CONTRACTS = {
    "wuyong-image": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=image"},
    "wuyong-less-ai-tone": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=less-ai-tone"},
    "wuyong-simplified-technical-chinese": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=simplified-technical-chinese"},
    "wuyong-answer-html": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=answer-html"},
    "wuyong-task-wizard": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard"},
    "wuyong-task-resume": {"model_discoverable": False, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=project-resume"},
    "wuyong-code-map": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=code-map"},
    "wuyong-architecture": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=architecture"},
    "wuyong-business-map": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=business-map"},
    "wuyong-business-knowledge": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=business-knowledge"},
    "wuyong-code-review": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=code-review"},
    "wuyong-workflow-runtime": {"model_discoverable": True, "public_modifier": True, "normalization_target": "task-wizard+route_modifier=workflow-runtime"},
}

DIRECT_ACTIVATION_ALLOWED = set(DISCOVERABLE_CONTRACTS)



REQUIRED_TOP_LEVEL = (

    "schema_version",

    "skill",

    "scheduling",

    "routing",

    "risk",

    "validation",

    "notes",

    "metadata_sync",

    "context",

    "invocation",

    "governance",

)

REQUIRED_SKILL_FIELDS = ("name", "version", "path", "role", "public_entry", "source_of_truth")

REQUIRED_SCHEDULING_FIELDS = (

    "intent_signatures",

    "when_to_use",

    "when_not_to_use",

    "menu_branches",

    "activation_priority",


    "compatible_skills",

    "conflicting_skills",

)

REQUIRED_ROUTING_FIELDS = (

    "public_menu_visible",

    "wizard_branches",

    "canonical_internal_name",

    "direct_activation",

    "references",

    "templates",

    "selftests",

)

REQUIRED_RISK_FIELDS = (

    "risk_level",

    "reads",

    "writes",

    "runs_commands",

    "uses_git",

    "may_commit",

    "may_push",

    "may_access_network",

    "may_access_credentials",

    "requires_user_confirmation",

    "forbidden_operations",

    "raw_evidence_policy",

)

REQUIRED_VALIDATION_FIELDS = (

    "required_files",

    "required_markers",

    "commands",

    "covered_by",

    "trigger_eval_cases",

)



ROLE_VALUES = {

    "public-entry",

    "execution-mode",

    "task-intake",

    "execution-support",

    "workflow-runtime",

    "runtime-foundation",

    "evidence-knowledge",

    "audit",

    "internal-support",

}

ACTIVATION_PRIORITY_VALUES = {"required", "likely", "fallback", "manual", "internal-only", "conditional"}

RISK_LEVEL_VALUES = {"low", "medium", "high", "critical", "unknown"}

RAW_EVIDENCE_VALUES = {"none", "artifact-root-only", "markdown-summary-only", "proposal-only"}

RISK_LEVEL_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3, "unknown": 99}

METADATA_SYNC_MODE_VALUES = {"manual", "generated", "hybrid"}

METADATA_SYNC_MANUAL_FIELDS = (

    "skill.discoverable",

    "routing.public_modifier",

    "routing.direct_activation.normalization_target",

    "scheduling",

    "risk",

    "notes",

    "validation.trigger_eval_cases",

    "context",

    "invocation",

    "governance",

)

METADATA_SYNC_GENERATED_FIELDS = (

    "skill",

    "routing.references",

    "routing.templates",

    "routing.selftests",

    "validation.required_files",

    "validation.commands",

)

METADATA_SYNC_TOOL = "scripts/sync_skill_capabilities_source_adapter.py.source"

NON_SKILL_WUYONG_TOKENS = {

    "wuyong-execution-synthetic",

    "wuyong-context-task",

    "wuyong-skill-capabilities",

    "wuyong-skill-versions",

    "wuyong-synthetic",

}



NON_SKILL_WUYONG_TOKENS.update(INTERNAL_MODULES)

_SOURCE_HASH_BYTES_CACHE: dict[Path, bytes] = {}

_GIT_DIRTY_PATHS_CACHE: dict[Path, set[str] | None] = {}





def rel(root: Path, path: Path) -> str:

    return path.relative_to(root).as_posix()





def add_problem(items: list[dict[str, str]], severity: str, location: str, message: str) -> None:

    items.append({"severity": severity, "location": location, "message": message})





def read_text(path: Path) -> str:

    try:

        return path.read_text(encoding="utf-8")

    except (UnicodeDecodeError, FileNotFoundError):

        fallback = read_tracked_text(path)

        if fallback is not None:

            return fallback

        raise





def read_tracked_text(path: Path) -> str | None:

    """Read tracked text through git when local security tooling encrypts bytes.



    New or modified protected JSON files can be unreadable in the working tree

    before commit. Prefer the index blob when present, then fall back to HEAD for

    clean tracked files.

    """



    try:

        rel_path = path.resolve().relative_to(ROOT).as_posix()

    except ValueError:

        return None

    git = shutil.which("git")

    if git is None:

        return None

    dirty_paths = git_dirty_paths(ROOT)

    if dirty_paths is not None and rel_path not in dirty_paths:

        content = subprocess.run(

            [git, "cat-file", "-p", f"HEAD:{rel_path}"],

            cwd=ROOT,

            text=True,

            encoding="utf-8",

            errors="strict",

            capture_output=True,

            check=False,

        )

        if content.returncode == 0:

            return content.stdout

    index_content = subprocess.run(

        [git, "cat-file", "-p", f":{rel_path}"],

        cwd=ROOT,

        text=True,

        encoding="utf-8",

        errors="strict",

        capture_output=True,

        check=False,

    )

    if index_content.returncode == 0:

        return index_content.stdout

    return None





def git_dirty_paths(root: Path = ROOT) -> set[str] | None:

    resolved_root = root.resolve()

    cached = _GIT_DIRTY_PATHS_CACHE.get(resolved_root)

    if cached is not None or resolved_root in _GIT_DIRTY_PATHS_CACHE:

        return cached

    git = shutil.which("git")

    if git is None:

        _GIT_DIRTY_PATHS_CACHE[resolved_root] = None

        return None

    status = subprocess.run(

        [git, "status", "--porcelain", "-z", "--untracked-files=no"],

        cwd=root,

        capture_output=True,

        check=False,

    )

    if status.returncode != 0:

        _GIT_DIRTY_PATHS_CACHE[resolved_root] = None

        return None

    dirty: set[str] = set()

    chunks = status.stdout.split(b"\0")

    index = 0

    while index < len(chunks):

        entry = chunks[index]

        if not entry:

            index += 1

            continue

        status_code = entry[:2].decode("ascii", errors="replace")

        raw_path = entry[3:]

        if raw_path:

            dirty.add(raw_path.decode("utf-8", errors="replace"))

        index += 1

        if "R" in status_code or "C" in status_code:

            index += 1

    _GIT_DIRTY_PATHS_CACHE[resolved_root] = dirty

    return dirty





def stable_json(data: Any) -> str:

    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"





def sha256_bytes(data: bytes) -> str:

    return hashlib.sha256(data).hexdigest()





def source_hash_bytes(path: Path) -> bytes:

    """Return stable logical bytes for metadata source hashing.



    Some local security tooling can present tracked text files as protected bytes

    in the working tree. Prefer readable working-tree text so dirty Markdown

    edits affect source hashes, then fall back to git content for protected JSON.

    True binary/unreadable files still hash their working-tree bytes.

    """



    try:

        data = path.read_text(encoding="utf-8").encode("utf-8")

        return data

    except (UnicodeDecodeError, FileNotFoundError):

        pass

    tracked = read_tracked_text(path)

    if tracked is not None:

        data = tracked.encode("utf-8")

        return data

    try:

        data = read_text(path).encode("utf-8")

    except (UnicodeDecodeError, FileNotFoundError):

        with open(path, "rb") as handle:

            data = handle.read()

    return data





def extract_json_document(text: str, path: Path, root: Path = ROOT) -> str:

    if text.lstrip().startswith("{"):

        return text

    fence = "```json"

    start = text.find(fence)

    if start == -1:

        raise ValueError(f"{rel(root, path)} must contain a ```json fenced block")

    json_start = text.find("\n", start)

    if json_start == -1:

        raise ValueError(f"{rel(root, path)} has an unterminated ```json fence")

    end = text.find("```", json_start + 1)

    if end == -1:

        raise ValueError(f"{rel(root, path)} has an unterminated ```json fenced block")

    return text[json_start + 1 : end].strip()





def load_version_registry(root: Path = ROOT) -> dict[str, Any]:
    return load_version_registry_document(root)





def registry_skills(root: Path = ROOT) -> list[dict[str, Any]]:

    data = load_version_registry(root)

    return SkillRegistry(root, data).entries()





def registry_skill_map(root: Path = ROOT) -> dict[str, dict[str, Any]]:

    return SkillRegistry(root, load_version_registry(root)).entry_map()





def parse_frontmatter(text: str) -> dict[str, str]:
    data, error = shared_extract_frontmatter(text)
    if error or data is None:
        return {}
    return {str(key): value for key, value in data.items() if isinstance(value, str)}





def load_capability(path: Path) -> dict[str, Any]:

    return json.loads(read_text(path))





def load_capability_schema(root: Path = ROOT) -> dict[str, Any]:

    return json.loads(read_text(root / CAPABILITY_SCHEMA))





def capability_path_for(item: dict[str, Any], root: Path = ROOT) -> Path:

    return root / str(item.get("path") or "") / CAPABILITY_FILENAME





def iter_capabilities(root: Path = ROOT) -> list[tuple[dict[str, Any], Path, dict[str, Any] | None]]:

    rows: list[tuple[dict[str, Any], Path, dict[str, Any] | None]] = []

    for item in registry_skills(root):

        path = capability_path_for(item, root)

        capability = load_capability(path) if path.exists() else None

        rows.append((item, path, capability))

    return rows





def now_iso8601() -> str:

    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")





def normalized_json_data(data: Any) -> str:

    return stable_json(data)





def sorted_files(root: Path, base: Path) -> list[Path]:

    if not base.exists():

        return []

    if base.is_file():

        return [base]

    ignored_parts = {"_artifacts", "__pycache__"}

    return sorted(

        path

        for path in base.rglob("*")

        if path.is_file() and not any(part in ignored_parts for part in path.parts)

    )





def relative_existing_files(root: Path, paths: list[Path]) -> list[str]:

    return sorted(rel(root, path) for path in paths if path.exists() and path.is_file())





def skill_source_files(root: Path, item: dict[str, Any]) -> list[Path]:

    skill_path = root / str(item.get("path") or "")

    files: list[Path] = []

    for filename in ("SKILL.md", "VERSION", "README.md"):

        path = skill_path / filename

        if path.exists() and path.is_file():

            files.append(path)

    for dirname in ("references", "templates", "scripts", "internal-runtime"):

        files.extend(sorted_files(root, skill_path / dirname))

    return sorted(set(files), key=lambda path: rel(root, path))


def capability_source_hashes(root: Path, item: dict[str, Any]) -> dict[str, Any]:

    files: dict[str, str] = {}
    cap_path = capability_path_for(item, root).resolve()

    for path in skill_source_files(root, item):
        if path.resolve() == cap_path:
            continue

        files[rel(root, path)] = "sha256:" + sha256_bytes(source_hash_bytes(path))

    aggregate = "sha256:" + sha256_bytes(stable_json(files).encode("utf-8"))

    return {

        "algorithm": "sha256",

        "aggregate": aggregate,

        "files": files,

    }





def skill_reference_files(root: Path, item: dict[str, Any]) -> list[str]:

    return relative_existing_files(root, sorted_files(root, root / str(item.get("path") or "") / "references"))





def skill_template_files(root: Path, item: dict[str, Any]) -> list[str]:

    return relative_existing_files(root, sorted_files(root, root / str(item.get("path") or "") / "templates"))





def skill_selftest_files(root: Path, item: dict[str, Any]) -> list[str]:

    skill_path = root / str(item.get("path") or "")

    files: list[Path] = []

    scripts_dir = skill_path / "scripts"

    if scripts_dir.exists():

        files.extend(path for path in sorted_files(root, scripts_dir) if "self-test" in path.name)

    files.extend(sorted_files(root, skill_path / "selftests"))

    internal_runtime = skill_path / "internal-runtime"

    if internal_runtime.exists():

        files.extend(
            path
            for path in sorted_files(root, internal_runtime)
            if (
                "selftest" in path.name.lower()
                or "self-test" in path.name.lower()
                or "selftests" in path.parts
            )
        )

    if str(item.get("name") or "") == "wuyong-task-wizard":

        files.append(root / "scripts" / "run_optimize_test_gate_selftest.py")

    return relative_existing_files(root, files)





def skill_required_files(root: Path, item: dict[str, Any]) -> list[str]:

    skill_path = root / str(item.get("path") or "")

    if str(item.get("name") or "") == "wuyong-task-wizard":
        required = [
            skill_path / "SKILL.md",
            skill_path / "VERSION",
            skill_path / CAPABILITY_FILENAME,
            skill_path / "internal-runtime" / "test-evidence" / "test_evidence.py",
            skill_path / "internal-runtime" / "test-evidence" / "selftest.py",
        ]
        readme = skill_path / "README.md"
        if readme.exists():
            required.append(readme)
        return relative_existing_files(root, required)

    required = [

        skill_path / "SKILL.md",

        skill_path / "VERSION",

        skill_path / CAPABILITY_FILENAME,

    ]

    readme = skill_path / "README.md"

    if readme.exists():

        required.append(readme)

    return relative_existing_files(root, required)





def skill_validation_commands(root: Path, item: dict[str, Any]) -> list[str]:

    skill_path = root / str(item.get("path") or "")

    path_value = str(item.get("path") or "")

    if str(item.get("name") or "") == "wuyong-less-ai-tone":
        return [f"python3 {path_value}/scripts/selftest.py", f"python3 {path_value}/scripts/lieflat_selftest.py",
                f"python3 {path_value}/scripts/english_selftest.py", f"python3 {path_value}/scripts/guide_sources_selftest.py",
                f"python3 {path_value}/scripts/zh_operations_selftest.py", f"python3 {path_value}/scripts/en_operations_selftest.py",
                f"python3 {path_value}/scripts/lieflat_operations_selftest.py", f"python3 {path_value}/scripts/pipeline_selftest.py"]

    if str(item.get("name") or "") in {"wuyong-answer-html", "wuyong-simplified-technical-chinese", "wuyong-image"}:
        return [f"python3 {path_value}/scripts/selftest.py"]

    if str(item.get("name") or "") == "wuyong-architecture":
        return [
            f"python3 -X utf8 -B {path_value}/selftests/platform_validation_selftest.py.source"
        ]

    if str(item.get("name") or "") == "wuyong-task-wizard":
        return [
            f"bash {path_value}/scripts/self-test.sh",
            "python3 scripts/run_optimize_test_gate_selftest.py",
        ]

    if str(item.get("name") or "") == "wuyong-workflow-runtime":
        return [
            f"bash {path_value}/scripts/self-test.sh",
            "python3 scripts/run_workflow_runtime_selftest.py",
            "python3 scripts/run_runtime_foundation_selftest.py",
            "python3 wuyong-workflow-runtime/scripts/workflow_orchestrator_contract_selftest.py",
            "python3 test/test_autonomous_loop_runtime.py",
            "python3 test/test_autonomous_workflow_bridge.py",
            "python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py validate-contract --contract wuyong-workflow-runtime/selftests/sample-workflow-contract.json --format json",
        ]

    if str(item.get("name") or "") == "wuyong-business-knowledge":
        return [
            f"python3 {path_value}/scripts/business_knowledge_selftest.py",
        ]

    if str(item.get("name") or "") == "wuyong-chrome-access":
        return [
            f"bash {path_value}/scripts/self-test.sh",
            "python3 scripts/run_chrome_access_selftest.py",
            "python3 scripts/validate_skills.py",
            "python3 scripts/wuyong_skill_versions.py verify",
            "python3 scripts/validate_skill_capabilities_source_adapter.py.source",
            "python3 scripts/build_skill_capability_registry_source_adapter.py.source --check",
        ]

    if (skill_path / "scripts" / "self-test.sh").exists():

        return [f"bash {path_value}/scripts/self-test.sh"]

    if (skill_path / "scripts" / "macos" / "self-test.sh").exists():

        return [f"bash {path_value}/scripts/macos/self-test.sh"]

    if (skill_path / "scripts" / "self-test.ps1").exists():

        return [f"powershell -ExecutionPolicy Bypass -File .\\{path_value}\\scripts\\self-test.ps1"]

    return ["python3 scripts/validate_skill_capabilities_source_adapter.py.source"]





def generated_skill_metadata(root: Path, item: dict[str, Any], capability: dict[str, Any] | None = None) -> dict[str, Any]:

    name = str(item.get("name") or "")

    skill_path_value = str(item.get("path") or "")

    version_path = root / skill_path_value / "VERSION"

    version = read_text(version_path).strip() if version_path.exists() else str(item.get("version") or "")

    existing_skill = capability.get("skill", {}) if isinstance(capability, dict) and isinstance(capability.get("skill"), dict) else {}

    raw_schema_version = capability.get("schema_version") if isinstance(capability, dict) else None

    schema_version = raw_schema_version if isinstance(raw_schema_version, str) else ""

    result = {

        "name": name,

        "path": skill_path_value,

        "public_entry": existing_skill.get("public_entry", name == PUBLIC_ENTRY),

        "role": existing_skill.get("role", "public-entry" if name == PUBLIC_ENTRY else "internal-support"),

        "source_of_truth": {

            "skill_md": f"{skill_path_value}/SKILL.md",

            "version_file": f"{skill_path_value}/VERSION",

            "version_registry": VERSION_REGISTRY,

        },

        "version": version,

    }

    if "discoverable" in existing_skill:

        result["discoverable"] = bool(existing_skill.get("discoverable"))

    elif name in DISCOVERABLE_CONTRACTS and (
        not isinstance(capability, dict) or schema_version == CURRENT_SCHEMA_VERSION
    ):

        result["discoverable"] = True

    invocation = (
        capability.get("invocation")
        if isinstance(capability, dict) and schema_version == CURRENT_SCHEMA_VERSION
        else None
    )

    if isinstance(invocation, dict) and isinstance(invocation.get("model_discoverable"), bool):

        result["discoverable"] = invocation["model_discoverable"]

    return result





def expected_generated_values(root: Path, item: dict[str, Any], capability: dict[str, Any] | None = None) -> dict[str, Any]:

    return {

        "skill": generated_skill_metadata(root, item, capability),

        "routing.references": skill_reference_files(root, item),

        "routing.templates": skill_template_files(root, item),

        "routing.selftests": skill_selftest_files(root, item),

        "validation.required_files": skill_required_files(root, item),

        "validation.commands": skill_validation_commands(root, item),

    }





def get_field(data: dict[str, Any], field_path: str) -> Any:

    value: Any = data

    for part in field_path.split("."):

        if not isinstance(value, dict):

            return None

        value = value.get(part)

    return value





def set_field(data: dict[str, Any], field_path: str, value: Any) -> None:

    target: dict[str, Any] = data

    parts = field_path.split(".")

    for part in parts[:-1]:

        existing = target.get(part)

        if not isinstance(existing, dict):

            existing = {}

            target[part] = existing

        target = existing

    target[parts[-1]] = value





def capability_sync_state(root: Path, item: dict[str, Any], capability: dict[str, Any] | None = None) -> dict[str, Any]:

    cap_path = capability_path_for(item, root)

    problems: list[dict[str, str]] = []

    if capability is None:

        if not cap_path.exists():

            add_problem(problems, "error", rel(root, cap_path), "capability metadata is missing")

            return {

                "status": "MISSING",

                "source_hash": "",

                "source_hashes": capability_source_hashes(root, item),

                "problems": problems,

            }

        try:

            capability = load_capability(cap_path)

        except Exception as exc:  # noqa: BLE001 - sync boundary.

            add_problem(problems, "error", rel(root, cap_path), f"capability metadata is not parseable: {exc}")

            return {

                "status": "INVALID",

                "source_hash": "",

                "source_hashes": capability_source_hashes(root, item),

                "problems": problems,

            }



    expected = expected_generated_values(root, item, capability)

    for field, expected_value in expected.items():

        if get_field(capability, field) != expected_value:

            add_problem(problems, "error", rel(root, cap_path), f"generated field {field} is stale")



    expected_hashes = capability_source_hashes(root, item)

    metadata_sync = capability.get("metadata_sync") if isinstance(capability, dict) else None

    if not isinstance(metadata_sync, dict):

        add_problem(problems, "error", rel(root, cap_path), "metadata_sync is missing or not an object")

    else:

        if metadata_sync.get("mode") not in METADATA_SYNC_MODE_VALUES:

            add_problem(problems, "error", rel(root, cap_path), "metadata_sync.mode has invalid value")

        if metadata_sync.get("source_hashes") != expected_hashes:

            add_problem(problems, "error", rel(root, cap_path), "metadata_sync.source_hashes is stale")

        manual_fields = metadata_sync.get("manual_fields")

        if not isinstance(manual_fields, list):

            add_problem(problems, "error", rel(root, cap_path), "metadata_sync.manual_fields must be an array")

        else:

            for field in METADATA_SYNC_MANUAL_FIELDS:

                if field not in manual_fields:

                    add_problem(problems, "error", rel(root, cap_path), f"metadata_sync.manual_fields missing {field}")

        generated_fields = metadata_sync.get("generated_fields")

        if not isinstance(generated_fields, list):

            add_problem(problems, "error", rel(root, cap_path), "metadata_sync.generated_fields must be an array")

        else:

            for field in METADATA_SYNC_GENERATED_FIELDS:

                if field not in generated_fields:

                    add_problem(problems, "error", rel(root, cap_path), f"metadata_sync.generated_fields missing {field}")

        if not isinstance(metadata_sync.get("last_synced_at"), str):

            add_problem(problems, "error", rel(root, cap_path), "metadata_sync.last_synced_at must be a string")

        if metadata_sync.get("sync_tool") != METADATA_SYNC_TOOL:

            add_problem(problems, "error", rel(root, cap_path), f"metadata_sync.sync_tool must be {METADATA_SYNC_TOOL}")



    return {

        "status": "STALE" if problems else "PASS",

        "source_hash": expected_hashes["aggregate"],

        "source_hashes": expected_hashes,

        "problems": problems,

    }





def synced_capability(root: Path, item: dict[str, Any], capability: dict[str, Any]) -> dict[str, Any]:

    was_stale = capability_sync_state(root, item, capability)["status"] != "PASS"

    updated = copy.deepcopy(capability)

    for field, value in expected_generated_values(root, item, updated).items():

        set_field(updated, field, value)



    existing_sync = capability.get("metadata_sync") if isinstance(capability.get("metadata_sync"), dict) else {}

    previous_synced_at = existing_sync.get("last_synced_at") if isinstance(existing_sync.get("last_synced_at"), str) else ""

    source_hashes = capability_source_hashes(root, item)

    updated["metadata_sync"] = {

        "generated_fields": list(METADATA_SYNC_GENERATED_FIELDS),

        "last_synced_at": now_iso8601() if was_stale or not previous_synced_at else previous_synced_at,

        "manual_fields": list(METADATA_SYNC_MANUAL_FIELDS),

        "mode": existing_sync.get("mode") if existing_sync.get("mode") in METADATA_SYNC_MODE_VALUES else "hybrid",

        "source_hashes": source_hashes,

        "sync_tool": METADATA_SYNC_TOOL,

    }



    return updated





def sync_capabilities(root: Path = ROOT, skill_name: str | None = None, write: bool = False) -> dict[str, Any]:

    problems: list[dict[str, str]] = []

    warnings: list[dict[str, str]] = []

    checked: list[dict[str, str]] = []

    registry = registry_skill_map(root)

    if skill_name and skill_name not in registry:

        add_problem(problems, "error", VERSION_REGISTRY, f"skill {skill_name} is not registered")

        selected = {}

    elif skill_name:

        selected = {skill_name: registry[skill_name]}

    else:

        selected = registry

    for name, item in selected.items():

        cap_path = capability_path_for(item, root)

        if not cap_path.exists():

            add_problem(problems, "error", rel(root, cap_path), "capability metadata is missing")

            checked.append({"name": name, "status": "MISSING"})

            continue

        try:

            capability = load_capability(cap_path)

        except Exception as exc:  # noqa: BLE001 - sync boundary.

            add_problem(problems, "error", rel(root, cap_path), f"capability metadata is not parseable: {exc}")

            checked.append({"name": name, "status": "INVALID"})

            continue

        if write:

            updated = synced_capability(root, item, capability)

            cap_path.write_text(stable_json(updated), encoding="utf-8")

            state = capability_sync_state(root, item, updated)

        else:

            state = capability_sync_state(root, item, capability)

        problems.extend(state["problems"])

        checked.append({"name": name, "status": state["status"], "source_hash": state["source_hash"]})

    return {

        "status": "FAIL" if problems else "PASS",

        "enabled": True,

        "checked_skills_count": len(checked),

        "mode": "write" if write else "check",

        "problems": problems,

        "warnings": warnings,

        "skills": checked,

    }





def json_path(parts: list[str | int]) -> str:

    value = "$"

    for part in parts:

        if isinstance(part, int):

            value += f"[{part}]"

        else:

            value += f".{part}"

    return value





def type_matches(instance: Any, expected_type: str) -> bool:

    if expected_type == "object":

        return isinstance(instance, dict)

    if expected_type == "array":

        return isinstance(instance, list)

    if expected_type == "string":

        return isinstance(instance, str)

    if expected_type == "boolean":

        return isinstance(instance, bool)

    return True





def minimal_json_schema_validate(instance: Any, schema: dict[str, Any], path: str = "$") -> list[dict[str, str]]:

    problems: list[dict[str, str]] = []

    expected_type = schema.get("type")

    if isinstance(expected_type, str) and not type_matches(instance, expected_type):

        add_problem(problems, "error", path, f"expected type {expected_type}")

        return problems

    all_of = schema.get("allOf")
    if isinstance(all_of, list):
        for index, subschema in enumerate(all_of):
            if isinstance(subschema, dict):
                problems.extend(
                    minimal_json_schema_validate(instance, subschema, f"{path}.allOf[{index}]")
                )

    condition = schema.get("if")
    if isinstance(condition, dict):
        condition_matches = not minimal_json_schema_validate(
            instance, condition, f"{path}.if"
        )
        selected = schema.get("then") if condition_matches else schema.get("else")
        if isinstance(selected, dict):
            branch = "then" if condition_matches else "else"
            problems.extend(
                minimal_json_schema_validate(instance, selected, f"{path}.{branch}")
            )



    if "const" in schema and instance != schema["const"]:

        add_problem(problems, "error", path, f"expected const {schema['const']!r}")

    if "enum" in schema and instance not in schema["enum"]:

        add_problem(problems, "error", path, f"value {instance!r} is not one of {schema['enum']!r}")



    if isinstance(instance, dict):

        required = schema.get("required", [])

        if isinstance(required, list):

            for key in required:

                if key not in instance:

                    add_problem(problems, "error", f"{path}.{key}", "missing required property")

        properties = schema.get("properties", {})

        if isinstance(properties, dict):

            for key, subschema in properties.items():

                if key in instance and isinstance(subschema, dict):

                    problems.extend(minimal_json_schema_validate(instance[key], subschema, f"{path}.{key}"))

            if schema.get("additionalProperties") is False:

                for key in sorted(set(instance) - set(properties)):

                    add_problem(problems, "error", f"{path}.{key}", "additional property is not allowed")



    if isinstance(instance, list):

        item_schema = schema.get("items")

        if isinstance(item_schema, dict):

            for index, item in enumerate(instance):

                problems.extend(minimal_json_schema_validate(item, item_schema, f"{path}[{index}]"))



    return problems





def validate_against_capability_schema(root: Path = ROOT) -> dict[str, Any]:

    schema = load_capability_schema(root)

    problems: list[dict[str, str]] = []

    engine = "builtin-minimal"

    validator = None

    try:

        from jsonschema import Draft202012Validator  # type: ignore



        validator = Draft202012Validator(schema)

        engine = "jsonschema"

    except Exception:

        validator = None



    checked = 0

    for item in registry_skills(root):

        name = str(item.get("name") or "")

        path = capability_path_for(item, root)

        if not path.exists():

            add_problem(problems, "error", rel(root, path), f"{name} is missing {CAPABILITY_FILENAME}")

            continue

        try:

            capability = load_capability(path)

        except Exception as exc:  # noqa: BLE001 - schema validation boundary.

            add_problem(problems, "error", rel(root, path), f"capability JSON is not parseable: {exc}")

            continue

        checked += 1

        if validator is not None:

            for error in sorted(validator.iter_errors(capability), key=lambda err: list(err.absolute_path)):

                location = f"{rel(root, path)}:{json_path(list(error.absolute_path))}"

                add_problem(problems, "error", location, error.message)

        else:

            for problem in minimal_json_schema_validate(capability, schema):

                add_problem(

                    problems,

                    problem["severity"],

                    f"{rel(root, path)}:{problem['location']}",

                    problem["message"],

                )

    return {

        "enabled": True,

        "engine": engine,

        "checked_skills_count": checked,

        "problems": problems,

        "status": "FAIL" if problems else "PASS",

    }





def risk_at_least(risk_level: Any, minimum: str) -> bool:

    return RISK_LEVEL_ORDER.get(str(risk_level), 99) >= RISK_LEVEL_ORDER[minimum]





def list_contains_any(values: Any, needles: tuple[str, ...]) -> bool:

    if not isinstance(values, list):

        return False

    text = "\n".join(str(item).lower() for item in values)

    return any(needle.lower() in text for needle in needles)





def duplicate_values(values: list[str]) -> list[str]:

    seen: set[str] = set()

    duplicates: set[str] = set()

    for value in values:

        if value in seen:

            duplicates.add(value)

        seen.add(value)

    return sorted(duplicates)





def validate_capabilities(root: Path = ROOT, use_schema: bool = False, use_sync: bool = False) -> dict[str, Any]:

    problems: list[dict[str, str]] = []

    warnings: list[dict[str, str]] = []

    registry_items = registry_skills(root)

    registry_names = [str(item.get("name") or "") for item in registry_items]

    for duplicate in duplicate_values(registry_names):

        add_problem(problems, "error", VERSION_REGISTRY, f"registry skill name is duplicated: {duplicate}")

    registry = registry_skill_map(root)

    public_entries: list[str] = []

    capability_skill_names: list[str] = []

    canonical_internal_names: list[str] = []

    schema_result: dict[str, Any] = {"enabled": False, "engine": "", "problems": [], "status": "SKIPPED"}

    sync_result: dict[str, Any] = {"enabled": False, "problems": [], "status": "SKIPPED"}



    for name, item in registry.items():

        skill_path = root / str(item.get("path") or "")

        cap_path = skill_path / CAPABILITY_FILENAME

        if not cap_path.exists():

            add_problem(problems, "error", rel(root, cap_path), f"{name} is missing {CAPABILITY_FILENAME}")

            continue

        try:

            capability = load_capability(cap_path)

        except Exception as exc:  # noqa: BLE001 - CLI validation boundary.

            add_problem(problems, "error", rel(root, cap_path), f"capability JSON is not parseable: {exc}")

            continue

        check_required_shape(root, cap_path, capability, problems)

        raw_schema_version = capability.get("schema_version")

        schema_version = raw_schema_version if isinstance(raw_schema_version, str) else ""

        if not isinstance(raw_schema_version, str):

            add_problem(problems, "error", rel(root, cap_path), "schema_version must be a string")

        elif schema_version not in SUPPORTED_SCHEMA_VERSIONS:

            add_problem(problems, "error", rel(root, cap_path), f"schema_version must be one of {sorted(SUPPORTED_SCHEMA_VERSIONS)!r}")



        skill = capability.get("skill", {}) if isinstance(capability.get("skill"), dict) else {}

        invocation = capability.get("invocation", {}) if isinstance(capability.get("invocation"), dict) else {}

        if schema_version == CURRENT_SCHEMA_VERSION:

            flags = [invocation.get(key) for key in ("user_entry", "model_discoverable", "internal_only")]

            if not all(isinstance(flag, bool) for flag in flags):

                add_problem(problems, "error", rel(root, cap_path), "invocation flags must be boolean")

            if invocation.get("internal_only") is True:

                add_problem(problems, "error", rel(root, cap_path), "public skills must set invocation.internal_only=false")

            if name in DIRECT_ACTIVATION_ALLOWED and invocation.get("user_entry") is not True:

                add_problem(problems, "error", rel(root, cap_path), "explicitly activatable capability must set invocation.user_entry=true")

            if skill.get("discoverable") is not invocation.get("model_discoverable"):

                add_problem(problems, "error", rel(root, cap_path), "skill.discoverable compatibility field must match invocation.model_discoverable")

        cap_name = str(skill.get("name") or "")

        cap_path_value = str(skill.get("path") or "")

        cap_version = str(skill.get("version") or "")

        if cap_name != name:

            add_problem(problems, "error", rel(root, cap_path), f"skill.name {cap_name!r} does not match registry {name!r}")

        if cap_name:

            capability_skill_names.append(cap_name)

        if cap_path_value != str(item.get("path") or ""):

            add_problem(

                problems,

                "error",

                rel(root, cap_path),

                f"skill.path {cap_path_value!r} does not match registry path {item.get('path')!r}",

            )

        if cap_version != str(item.get("version") or ""):

            add_problem(

                problems,

                "error",

                rel(root, cap_path),

                f"skill.version {cap_version!r} does not match registry version {item.get('version')!r}",

            )



        version_path = skill_path / "VERSION"

        if version_path.exists() and read_text(version_path).strip() != cap_version:

            add_problem(problems, "error", rel(root, cap_path), "skill.version does not match VERSION")

        skill_md = skill_path / "SKILL.md"

        if skill_md.exists():

            frontmatter = parse_frontmatter(read_text(skill_md))

            if frontmatter.get("name") != cap_name:

                add_problem(problems, "error", rel(root, cap_path), "skill.name does not match SKILL.md frontmatter")



        if skill.get("public_entry") is True:

            public_entries.append(name)

        if name != PUBLIC_ENTRY and skill.get("public_entry") is True:

            add_problem(problems, "error", rel(root, cap_path), "only wuyong-task-wizard may set public_entry=true")

        routing = capability.get("routing", {}) if isinstance(capability.get("routing"), dict) else {}

        if routing.get("public_menu_visible") is not False:

            add_problem(
                problems,
                "error",
                rel(root, cap_path),
                "skills must set routing.public_menu_visible=false; public entry uses direct instruction analysis without a menu",
            )

        if routing.get("canonical_internal_name") != name:

            add_problem(problems, "error", rel(root, cap_path), "routing.canonical_internal_name must match skill name")

        canonical = str(routing.get("canonical_internal_name") or "")

        if canonical:

            canonical_internal_names.append(canonical)

        direct_activation = routing.get("direct_activation", {})

        if not isinstance(direct_activation, dict):

            add_problem(problems, "error", rel(root, cap_path), "routing.direct_activation must be an object")

            direct_activation = {}

        allowed = direct_activation.get("allowed")

        if not isinstance(allowed, bool):

            add_problem(problems, "error", rel(root, cap_path), "routing.direct_activation.allowed must be boolean")

        syntax = direct_activation.get("syntax")

        if not isinstance(syntax, list):

            add_problem(problems, "error", rel(root, cap_path), "routing.direct_activation.syntax must be an array")

        reason = direct_activation.get("reason")

        if not isinstance(reason, str):

            add_problem(problems, "error", rel(root, cap_path), "routing.direct_activation.reason must be a string")
        discoverable = skill.get("discoverable")
        public_modifier = routing.get("public_modifier")
        raw_normalization_target = direct_activation.get("normalization_target")
        normalization_target = raw_normalization_target if isinstance(raw_normalization_target, str) else ""
        explicit_contract_fields = (
            "discoverable" in skill
            or "public_modifier" in routing
            or "normalization_target" in direct_activation
        )
        validate_discoverability_contract = (
            schema_version == CURRENT_SCHEMA_VERSION or explicit_contract_fields
        )
        if "discoverable" in skill and not isinstance(discoverable, bool):
            add_problem(problems, "error", rel(root, cap_path), "skill.discoverable must be boolean")
        if "public_modifier" in routing and not isinstance(public_modifier, bool):
            add_problem(problems, "error", rel(root, cap_path), "routing.public_modifier must be boolean")
        if "normalization_target" in direct_activation and not isinstance(raw_normalization_target, str):
            add_problem(problems, "error", rel(root, cap_path), "routing.direct_activation.normalization_target must be a string")
        if validate_discoverability_contract:
            if public_modifier is True and discoverable is not True:
                add_problem(problems, "error", rel(root, cap_path), "public_modifier=true requires discoverable=true")
            if allowed is True and not normalization_target:
                add_problem(problems, "error", rel(root, cap_path), "allowed direct activation requires normalization_target")
            contract = DISCOVERABLE_CONTRACTS.get(name)
            if contract is not None:
                if schema_version not in {"1.1", CURRENT_SCHEMA_VERSION}:
                    add_problem(problems, "error", rel(root, cap_path), "discoverable target must use schema_version 1.1 or 1.2")
                if discoverable is not contract["model_discoverable"]:
                    add_problem(problems, "error", rel(root, cap_path), "skill.discoverable does not match invocation contract")
                if public_modifier is not contract["public_modifier"]:
                    add_problem(problems, "error", rel(root, cap_path), "routing.public_modifier does not match discoverable contract")
                if allowed is not True:
                    add_problem(problems, "error", rel(root, cap_path), "discoverable target must allow explicit activation")
                if normalization_target != contract["normalization_target"]:
                    add_problem(problems, "error", rel(root, cap_path), "normalization_target does not match discoverable contract")
            elif discoverable is True:
                add_problem(problems, "error", rel(root, cap_path), "discoverable=true requires a discoverable contract")
            if public_modifier is True and contract is None:
                add_problem(problems, "error", rel(root, cap_path), "public_modifier=true requires a discoverable contract")

        if allowed is True and name not in DIRECT_ACTIVATION_ALLOWED:

            add_problem(problems, "error", rel(root, cap_path), "direct activation is only allowed for documented entry/helper skills")



        scheduling = capability.get("scheduling", {}) if isinstance(capability.get("scheduling"), dict) else {}

        if scheduling.get("activation_priority") not in ACTIVATION_PRIORITY_VALUES:

            add_problem(problems, "error", rel(root, cap_path), "scheduling.activation_priority has invalid value")




        role = skill.get("role")

        if role not in ROLE_VALUES:

            add_problem(problems, "error", rel(root, cap_path), "skill.role has invalid value")

        risk = capability.get("risk", {}) if isinstance(capability.get("risk"), dict) else {}

        if risk.get("risk_level") not in RISK_LEVEL_VALUES:

            add_problem(problems, "error", rel(root, cap_path), "risk.risk_level has invalid value")

        if risk.get("raw_evidence_policy") not in RAW_EVIDENCE_VALUES:

            add_problem(problems, "error", rel(root, cap_path), "risk.raw_evidence_policy has invalid value")

        for key in (

            "runs_commands",

            "uses_git",

            "may_commit",

            "may_push",

            "may_access_network",

            "may_access_credentials",

        ):

            if not isinstance(risk.get(key), bool):

                add_problem(problems, "error", rel(root, cap_path), f"risk.{key} must be boolean")

        if risk.get("may_access_credentials") is True and not risk_at_least(risk.get("risk_level"), "medium"):

            add_problem(problems, "error", rel(root, cap_path), "may_access_credentials=true requires risk_level at least medium")

        if risk.get("may_commit") is True and not risk_at_least(risk.get("risk_level"), "high"):

            add_problem(problems, "error", rel(root, cap_path), "may_commit=true requires risk_level at least high")

        if risk.get("may_push") is True and not risk_at_least(risk.get("risk_level"), "high"):

            add_problem(problems, "error", rel(root, cap_path), "may_push=true requires risk_level at least high")

        if risk.get("runs_commands") is True and risk.get("uses_git") is True and not risk_at_least(risk.get("risk_level"), "high"):

            add_problem(problems, "error", rel(root, cap_path), "runs_commands=true with uses_git=true requires risk_level at least high")

        if direct_activation.get("allowed") is True and risk.get("may_access_credentials") is True:

            if not risk_at_least(risk.get("risk_level"), "medium"):

                add_problem(problems, "error", rel(root, cap_path), "direct activation with credential risk requires risk_level at least medium")

            if not risk.get("requires_user_confirmation"):

                add_problem(problems, "error", rel(root, cap_path), "direct activation with credential risk requires confirmation gates")

        if list_contains_any(risk.get("reads"), ("cookie", "storage", "session", "credential")) and risk.get("may_access_credentials") is False:

            add_problem(warnings, "warning", rel(root, cap_path), "reads mention session/credential-like material but may_access_credentials=false")



        validation = capability.get("validation", {}) if isinstance(capability.get("validation"), dict) else {}
        required_markers = validation.get("required_markers")
        if not isinstance(required_markers, list):
            add_problem(problems, "error", rel(root, cap_path), "validation.required_markers must be an array")
        else:
            seen_markers: set[str] = set()
            for marker in required_markers:
                if not isinstance(marker, str) or not marker:
                    add_problem(problems, "error", rel(root, cap_path), "validation.required_markers entries must be non-empty strings")
                elif marker in seen_markers:
                    add_problem(
                        problems,
                        "error",
                        rel(root, cap_path),
                        f"validation.required_markers entries must be unique: {marker!r}",
                    )
                else:
                    seen_markers.add(marker)

            source_of_truth = skill.get("source_of_truth") if isinstance(skill.get("source_of_truth"), dict) else {}
            skill_md_value = source_of_truth.get("skill_md")
            if not isinstance(skill_md_value, str) or not skill_md_value:
                add_problem(problems, "error", rel(root, cap_path), "skill.source_of_truth.skill_md must identify the marker source")
            else:
                skill_md_path = Path(skill_md_value)
                marker_source_path = root / skill_md_path
                marker_source_resolved: Path | None = None
                if skill_md_path.is_absolute() or ".." in skill_md_path.parts:
                    add_problem(
                        problems,
                        "error",
                        rel(root, cap_path),
                        "skill.source_of_truth.skill_md must be a repository-relative path without parent traversal",
                    )
                else:
                    marker_source_resolved = marker_source_path.resolve()
                    try:
                        marker_source_resolved.relative_to(root.resolve())
                    except ValueError:
                        add_problem(
                            problems,
                            "error",
                            rel(root, cap_path),
                            "skill.source_of_truth.skill_md must stay within the repository root",
                        )
                        marker_source_resolved = None

                expected_skill_md = (cap_path.parent / "SKILL.md").resolve()
                if marker_source_resolved is not None and marker_source_resolved != expected_skill_md:
                    add_problem(
                        problems,
                        "error",
                        rel(root, cap_path),
                        f"skill.source_of_truth.skill_md must identify the declared skill SKILL.md: {skill_md_value}",
                    )
                elif marker_source_resolved is not None and not marker_source_path.is_file():
                    add_problem(
                        problems,
                        "error",
                        rel(root, cap_path),
                        f"validation.required_markers source is missing: {skill_md_value}",
                    )
                elif marker_source_resolved is not None:
                    marker_source_text = read_text(marker_source_path)
                    for marker in required_markers:
                        if isinstance(marker, str) and marker and marker not in marker_source_text:
                            add_problem(
                                problems,
                                "error",
                                rel(root, cap_path),
                                f"validation.required_markers entry is absent from {skill_md_value}: {marker!r}",
                            )

        commands = validation.get("commands")

        if not isinstance(commands, list) or not commands:

            add_problem(problems, "error", rel(root, cap_path), "validation.commands must contain at least one command")

        trigger_cases = validation.get("trigger_eval_cases", {})

        if not isinstance(trigger_cases, dict):

            add_problem(problems, "error", rel(root, cap_path), "validation.trigger_eval_cases must be an object")

        else:

            for key in ("should_trigger", "should_not_trigger"):

                if not isinstance(trigger_cases.get(key), list):

                    add_problem(problems, "error", rel(root, cap_path), f"validation.trigger_eval_cases.{key} must be an array")



        notes = capability.get("notes", {}) if isinstance(capability.get("notes"), dict) else {}

        unknowns = notes.get("unknowns", [])

        if notes.get("manual_review_required") is True and not unknowns:

            add_problem(warnings, "warning", rel(root, cap_path), "manual_review_required=true should explain unknowns")

        metadata_sync = capability.get("metadata_sync", {}) if isinstance(capability.get("metadata_sync"), dict) else {}

        if metadata_sync:

            if metadata_sync.get("mode") not in METADATA_SYNC_MODE_VALUES:

                add_problem(problems, "error", rel(root, cap_path), "metadata_sync.mode has invalid value")

            for key in ("manual_fields", "generated_fields"):

                if not isinstance(metadata_sync.get(key), list):

                    add_problem(problems, "error", rel(root, cap_path), f"metadata_sync.{key} must be an array")

            if not isinstance(metadata_sync.get("source_hashes"), dict):

                add_problem(problems, "error", rel(root, cap_path), "metadata_sync.source_hashes must be an object")

            if not isinstance(metadata_sync.get("last_synced_at"), str):

                add_problem(problems, "error", rel(root, cap_path), "metadata_sync.last_synced_at must be a string")

            if metadata_sync.get("sync_tool") != METADATA_SYNC_TOOL:

                add_problem(problems, "error", rel(root, cap_path), f"metadata_sync.sync_tool must be {METADATA_SYNC_TOOL}")

        else:

            add_problem(problems, "error", rel(root, cap_path), "metadata_sync must be an object")



    if public_entries != [PUBLIC_ENTRY]:

        add_problem(

            problems,

            "error",

            VERSION_REGISTRY,

            f"public entry must be exactly {PUBLIC_ENTRY}; found {public_entries}",

        )

    for duplicate in duplicate_values(capability_skill_names):

        add_problem(problems, "error", VERSION_REGISTRY, f"capability skill.name is duplicated: {duplicate}")

    for duplicate in duplicate_values(canonical_internal_names):

        add_problem(problems, "error", VERSION_REGISTRY, f"routing.canonical_internal_name is duplicated: {duplicate}")

    registry_path = root / CAPABILITY_REGISTRY

    if registry_path.exists():

        try:

            generated_registry = json.loads(read_text(registry_path))

            generated_names = [

                str(item.get("name") or "")

                for item in generated_registry.get("skills", [])

                if isinstance(item, dict)

            ]

            for duplicate in duplicate_values(generated_names):

                add_problem(problems, "error", CAPABILITY_REGISTRY, f"generated capability registry skill name is duplicated: {duplicate}")

        except Exception as exc:  # noqa: BLE001 - validation should report all metadata errors.

            add_problem(problems, "error", CAPABILITY_REGISTRY, f"generated capability registry is not parseable: {exc}")

    if use_schema:

        schema_result = validate_against_capability_schema(root)

        problems.extend(schema_result["problems"])

    if use_sync:

        sync_result = sync_capabilities(root, write=False)

        problems.extend(sync_result["problems"])



    return {

        "status": "FAIL" if problems else "PASS",

        "checked_skills_count": len(registry),

        "problems": problems,

        "warnings": warnings,

        "schema_validation": schema_result,

        "sync_validation": sync_result,

    }





def check_required_shape(root: Path, path: Path, capability: dict[str, Any], problems: list[dict[str, str]]) -> None:

    for key in REQUIRED_TOP_LEVEL:

        if key not in capability:

            add_problem(problems, "error", rel(root, path), f"missing top-level field: {key}")

    skill = capability.get("skill")

    if isinstance(skill, dict):

        for key in REQUIRED_SKILL_FIELDS:

            if key not in skill:

                add_problem(problems, "error", rel(root, path), f"missing skill field: {key}")

        source = skill.get("source_of_truth")

        if isinstance(source, dict):

            for key in ("version_registry", "skill_md", "version_file"):

                if key not in source:

                    add_problem(problems, "error", rel(root, path), f"missing source_of_truth field: {key}")

        else:

            add_problem(problems, "error", rel(root, path), "skill.source_of_truth must be an object")

    else:

        add_problem(problems, "error", rel(root, path), "skill must be an object")

    for section, required in (

        ("scheduling", REQUIRED_SCHEDULING_FIELDS),

        ("routing", REQUIRED_ROUTING_FIELDS),

        ("risk", REQUIRED_RISK_FIELDS),

        ("validation", REQUIRED_VALIDATION_FIELDS),

    ):

        value = capability.get(section)

        if not isinstance(value, dict):

            add_problem(problems, "error", rel(root, path), f"{section} must be an object")

            continue

        for key in required:

            if key not in value:

                add_problem(problems, "error", rel(root, path), f"missing {section} field: {key}")





def scan_skill_names_in_text(text: str) -> set[str]:

    return set(re.findall(r"\bwuyong-[a-z0-9-]+\b", text)) - NON_SKILL_WUYONG_TOKENS





def registered_name_set(root: Path = ROOT) -> set[str]:

    return set(registry_skill_map(root))





def docs_current_count_drift(root: Path, registry_count: int) -> list[dict[str, str]]:

    items: list[dict[str, str]] = []

    docs = ["README.md", "WUYONG_SKILL_CLUSTER.md"]

    patterns = (

        re.compile(r"当前[^。\n]*?repo-managed[^。\n]*?skill[^。\n]*?数量为\s*(\d+)", re.I),

        re.compile(r"当前[^。\n]*?(\d+)\s+repo-managed\s+`wuyong-\*`\s+skills", re.I),

        re.compile(r"当前集群登记[:：][\s\S]{0,120}?-\s*(\d+)\s+repo-managed\s+`wuyong-\*`\s+skills", re.I),

    )

    for relative in docs:

        path = root / relative

        if not path.exists():

            continue

        text = read_text(path)

        for pattern in patterns:

            for match in pattern.finditer(text):

                value = int(match.group(1))

                if value != registry_count:

                    add_problem(

                        items,

                        "error",

                        relative,

                        f"current repo-managed skill count says {value}, registry has {registry_count}",

                    )

    return items





def build_registry_data(root: Path = ROOT, generated_at: str | None = None) -> dict[str, Any]:

    registry = load_version_registry(root)

    try:

        from context_governance import audit as context_governance_audit

        context_report = context_governance_audit(root)

        context_by_skill = {row["skill"]: row for row in context_report.get("skills", [])}

    except Exception:

        context_report = {"status": "UNAVAILABLE", "problems": ["context governance audit unavailable"]}

        context_by_skill = {}

    skills: list[dict[str, Any]] = []

    drift_items = compute_drift_items(root)

    stale_skills: list[str] = []

    for item in registry.get("skills", []):

        cap_path = capability_path_for(item, root)

        capability = load_capability(cap_path) if cap_path.exists() else {}

        skill = capability.get("skill", {}) if isinstance(capability.get("skill"), dict) else {}

        schema_version = capability.get("schema_version")

        invocation = (

            capability.get("invocation", {})

            if schema_version == CURRENT_SCHEMA_VERSION and isinstance(capability.get("invocation"), dict)

            else {}

        )

        registry_invocation = (

            invocation

            if schema_version == CURRENT_SCHEMA_VERSION

            else context_by_skill.get(str(item.get("name") or ""), {}).get(

                "invocation", capability.get("invocation", {})

            )

        )

        scheduling = capability.get("scheduling", {}) if isinstance(capability.get("scheduling"), dict) else {}

        routing = capability.get("routing", {}) if isinstance(capability.get("routing"), dict) else {}
        direct_activation = routing.get("direct_activation", {}) if isinstance(routing.get("direct_activation"), dict) else {}

        risk = capability.get("risk", {}) if isinstance(capability.get("risk"), dict) else {}

        context_row = context_by_skill.get(str(item.get("name") or ""), {})

        sync_state = capability_sync_state(root, item, capability if capability else None)

        if sync_state["status"] != "PASS":

            stale_skills.append(str(item.get("name") or ""))

        skills.append(

            {

                "activation_priority": scheduling.get("activation_priority", ""),

                "context_cost": context_row.get("context_cost", {}),

                "delta_from_baseline": context_row.get("delta_from_baseline", {}),

                "capability_path": rel(root, cap_path),
                "direct_activation_allowed": bool(direct_activation.get("allowed", False)),

                "discoverable": bool(

                    invocation.get("model_discoverable", False)

                    if schema_version == CURRENT_SCHEMA_VERSION

                    else skill.get("discoverable", False)

                ),

                "invocation": registry_invocation,

                "governance": capability.get("governance", {}),

                "may_access_credentials": risk.get("may_access_credentials", False),

                "may_access_network": risk.get("may_access_network", False),

                "may_commit": risk.get("may_commit", False),

                "may_push": risk.get("may_push", False),

                "name": item.get("name", ""),
                "normalization_target": str(direct_activation.get("normalization_target") or ""),


                "path": item.get("path", ""),

                "public_entry": skill.get("public_entry", False),
                "public_modifier": bool(routing.get("public_modifier", False)),


                "requires_user_confirmation": risk.get("requires_user_confirmation", []),

                "risk_level": risk.get("risk_level", "unknown"),

                "role": skill.get("role", ""),

                "runs_commands": risk.get("runs_commands", False),

                "source_hash": sync_state.get("source_hash", ""),

                "sync_status": sync_state["status"],

                "uses_git": risk.get("uses_git", False),

                "version": item.get("version", ""),

                "wizard_branches": routing.get("wizard_branches", []),

            }

        )

    return {

        "drift": {

            "items": drift_items,

            "status": "FAIL" if any(item["severity"] == "error" for item in drift_items) else ("WARN" if drift_items else "PASS"),

        },

        "generated_at": generated_at or now_iso8601(),

        "schema_version": CURRENT_SCHEMA_VERSION,

        "context_governance": {

            "status": context_report.get("status", "UNAVAILABLE"),

            "problems": context_report.get("problems", []),

        },

        "skills": skills,

        "source_of_truth": {

            "version_registry": VERSION_REGISTRY,

        },

        "sync": {

            "source_hashes_included": True,

            "stale_skills": stale_skills,

            "status": "STALE" if stale_skills else "PASS",

        },

    }





def compute_drift_items(root: Path = ROOT) -> list[dict[str, str]]:

    items: list[dict[str, str]] = []

    registry = registry_skill_map(root)

    names = set(registry)

    capabilities: dict[str, dict[str, Any]] = {}

    public_entries: list[str] = []



    for name, item in registry.items():

        path = capability_path_for(item, root)

        if not path.exists():

            add_problem(items, "error", rel(root, path), "registered skill is missing capability metadata")

            continue

        try:

            capability = load_capability(path)

        except Exception as exc:  # noqa: BLE001 - drift report boundary.

            add_problem(items, "error", rel(root, path), f"capability metadata is not parseable: {exc}")

            continue

        capabilities[name] = capability

        skill = capability.get("skill", {}) if isinstance(capability.get("skill"), dict) else {}

        if skill.get("name") != name:

            add_problem(items, "error", rel(root, path), "capability skill.name does not match registry")

        if skill.get("path") != item.get("path"):

            add_problem(items, "error", rel(root, path), "capability skill.path does not match registry")

        if skill.get("version") != item.get("version"):

            add_problem(items, "error", rel(root, path), "capability skill.version does not match registry")

        version_path = root / str(item.get("path") or "") / "VERSION"

        if version_path.exists() and read_text(version_path).strip() != skill.get("version"):

            add_problem(items, "error", rel(root, path), "capability skill.version does not match VERSION")

        if skill.get("public_entry") is True:

            public_entries.append(name)



    if public_entries != [PUBLIC_ENTRY]:

        add_problem(items, "error", VERSION_REGISTRY, f"public_entry must be exactly {PUBLIC_ENTRY}; found {public_entries}")



    routing_path = root / "wuyong-task-wizard" / "references" / "routing-matrix.md"

    if routing_path.exists():

        for name in sorted(scan_skill_names_in_text(read_text(routing_path)) - names):

            add_problem(items, "error", rel(root, routing_path), f"routing matrix references unregistered skill {name}")



    coverage_path = root / "wuyong-task-wizard" / "references" / "internal-skill-coverage.md"

    if coverage_path.exists():

        coverage = read_text(coverage_path)

        for name in sorted(names - {PUBLIC_ENTRY}):

            if name not in coverage:

                add_problem(items, "error", rel(root, coverage_path), f"internal coverage missing {name}")



    for base in ("selftests",):

        base_path = root / base

        if not base_path.exists():

            continue

        for path in sorted(base_path.rglob("*")):

            if not path.is_file() or path.suffix not in {".md", ".txt", ".json", ".py"}:

                continue

            try:

                text = read_text(path)

            except UnicodeDecodeError:

                continue

            for name in sorted(scan_skill_names_in_text(text) - names):

                add_problem(items, "error", rel(root, path), f"{base} references unregistered skill {name}")



    items.extend(docs_current_count_drift(root, len(names)))

    return items





def read_existing_capability_registry_generated_at(root: Path = ROOT) -> str | None:

    path = root / CAPABILITY_REGISTRY

    if not path.exists():

        return None

    try:

        data = json.loads(read_text(path))

    except Exception:

        return None

    value = data.get("generated_at")

    return str(value) if value else None
