#!/usr/bin/env python3
"""V0.4 deterministic project .code-map read-only scan plan protocol."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any


DEFAULT_EXCLUDES = ["node_modules", "dist", "build", "target", ".git", ".venv", "__pycache__"]
PLANNED_INDEXES = [
    "files.jsonl",
    "routes.jsonl",
    "api_endpoints.jsonl",
    "db_schema.jsonl",
    "tests.jsonl",
    "test_coverage.jsonl",
]
TEXT_EXTENSIONS = {
    ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".xml",
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".go",
    ".rs", ".cs", ".php", ".rb", ".sql", ".sh", ".ps1",
}

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def write_text_lf(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def print_json(data: Any) -> None:
    print(dump_json(data))


def normalize_path(path: Path) -> str:
    return path.as_posix()


def read_text(path: Path, max_bytes: int = 200_000) -> str:
    data = path.read_bytes()
    if len(data) > max_bytes:
        data = data[:max_bytes]
    return data.decode("utf-8-sig", errors="replace")


def parse_scalar(value: str) -> Any:
    value = value.strip()
    if value == "[]":
        return []
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
        return value[1:-1]
    return value


def parse_minimal_yaml(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = {}
    current_key: str | None = None
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        stripped = line.strip()
        if stripped.startswith("- ") and current_key:
            data.setdefault(current_key, []).append(parse_scalar(stripped[2:]))
            continue
        if ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value == "":
            data[key] = []
            current_key = key
        else:
            data[key] = parse_scalar(value)
            current_key = None
    return data


def load_authorization(path: str | None) -> tuple[dict[str, Any], list[str]]:
    if not path:
        return {
            "授权级别": "write_authorized",
            "允许写入代码地图": True,
        }, []
    auth_path = Path(path)
    if not auth_path.is_file():
        return {}, [f"授权文件不存在: {path}"]
    try:
        if auth_path.suffix.lower() == ".json":
            return json.loads(auth_path.read_text(encoding="utf-8-sig")), []
        return parse_minimal_yaml(auth_path), []
    except (OSError, json.JSONDecodeError) as exc:
        return {}, [f"授权文件读取失败: {type(exc).__name__}: {exc}"]


def as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if isinstance(value, str) and value:
        return [value]
    return []


def resolve_policy_paths(project_root: Path, values: list[str]) -> list[Path]:
    paths: list[Path] = []
    for value in values:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = project_root / candidate
        try:
            paths.append(candidate.resolve())
        except OSError:
            paths.append(candidate.absolute())
    return paths


def is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def matches_named_exclude(relative: Path, excludes: set[str]) -> bool:
    return any(part in excludes for part in relative.parts)


def is_allowed(path: Path, allowed_paths: list[Path]) -> bool:
    # A file-scoped allowlist still needs to traverse its parent directories,
    # but it must not broaden into sibling files or directories.
    return any(is_relative_to(path, allowed) or is_relative_to(allowed, path) for allowed in allowed_paths)


def is_no_touch(path: Path, no_touch_paths: list[Path]) -> bool:
    return any(path == no_touch or is_relative_to(path, no_touch) for no_touch in no_touch_paths)


def candidate(kind: str, name: str, file_path: str, line_no: int, snippet: str) -> dict[str, Any]:
    return {
        "类型": kind,
        "名称": name,
        "文件": file_path,
        "行号": line_no,
        "片段": snippet.strip()[:240],
        "置信度": "未验证",
        "证据类型": "source_line_candidate",
    }


def relation_candidate(kind: str, name: str, source_file: str, target_file: str, snippet: str) -> dict[str, Any]:
    return {
        "类型": kind,
        "名称": name,
        "源文件": source_file,
        "目标文件": target_file,
        "文件": target_file,
        "行号": 1,
        "片段": snippet.strip()[:240],
        "置信度": "未验证",
        "证据类型": "source_line_candidate",
    }


def classify_inventory(files: list[Path], project_root: Path) -> dict[str, list[str]]:
    inventory = {
        "files": [],
        "governance_files": [],
        "manifest_files": [],
        "source_files": [],
        "test_files": [],
    }
    for path in sorted(files):
        rel = Path(path.relative_to(project_root))
        rel_posix = normalize_path(rel)
        inventory["files"].append(rel_posix)
        lower = rel_posix.lower()
        if rel.name in {"README.md", "AGENTS.md", "CLAUDE.md"} or lower.startswith("docs/"):
            inventory["governance_files"].append(rel_posix)
        if rel.name in {"package.json", "pyproject.toml", "pom.xml", "build.gradle", "Cargo.toml"}:
            inventory["manifest_files"].append(rel_posix)
        if lower.startswith("src/"):
            inventory["source_files"].append(rel_posix)
        if "/tests/" in f"/{lower}" or re.search(r"\.(test|spec|e2e)\.", lower):
            inventory["test_files"].append(rel_posix)
    return inventory


def collect_files(project_root: Path, allowed_paths: list[Path], excludes: set[str], no_touch_paths: list[Path], risks: list[str]) -> list[Path]:
    files: list[Path] = []
    for current, dirs, filenames in os.walk(project_root):
        current_path = Path(current).resolve()
        rel = current_path.relative_to(project_root)
        dirs[:] = [
            name for name in dirs
            if not matches_named_exclude(rel / name, excludes)
            and not is_no_touch((current_path / name).resolve(), no_touch_paths)
            and is_allowed((current_path / name).resolve(), allowed_paths)
        ]
        if matches_named_exclude(rel, excludes) or is_no_touch(current_path, no_touch_paths) or not is_allowed(current_path, allowed_paths):
            continue
        for filename in filenames:
            path = (current_path / filename).resolve()
            rel_file = path.relative_to(project_root)
            if matches_named_exclude(rel_file, excludes) or is_no_touch(path, no_touch_paths) or not is_allowed(path, allowed_paths):
                continue
            files.append(path)
    if not files:
        risks.append("允许范围内未发现可读取文件。")
    return files


def detect_candidates(files: list[Path], project_root: Path, risks: list[str]) -> dict[str, list[dict[str, Any]]]:
    result = {
        "api_endpoints": [],
        "service_methods": [],
        "db_tables": [],
        "device_commands": [],
        "external_systems": [],
        "tests": [],
        "test_coverage": [],
        "business_terms": [],
    }
    for path in sorted(files):
        rel = normalize_path(path.relative_to(project_root))
        lower = rel.lower()
        if "/tests/" in f"/{lower}" or re.search(r"\.(test|spec|e2e)\.", lower):
            result["tests"].append(candidate("测试候选", Path(rel).stem, rel, 1, rel))
        if path.suffix and path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        try:
            text = read_text(path)
        except OSError as exc:
            risks.append(f"读取失败: {rel}: {exc}")
            continue
        current_class = ""
        for line_no, line in enumerate(text.splitlines(), start=1):
            scan_line(line, line_no, rel, result, current_class)
            class_match = re.search(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*Service)\b", line)
            if class_match:
                current_class = class_match.group(1)
                result["service_methods"].append(candidate("服务方法候选", current_class, rel, line_no, line))
            method_match = re.search(r"^\s*(?:public\s+|private\s+|protected\s+|async\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(", line)
            if current_class and method_match and method_match.group(1) not in {"if", "for", "while", "switch", "function"}:
                result["service_methods"].append(candidate("服务方法候选", f"{current_class}.{method_match.group(1)}", rel, line_no, line))
    result["test_coverage"] = detect_test_coverage_candidates(files, project_root)
    return {key: dedupe_candidates(value) for key, value in result.items()}


def detect_test_coverage_candidates(files: list[Path], project_root: Path) -> list[dict[str, Any]]:
    rel_paths = [normalize_path(path.relative_to(project_root)) for path in sorted(files)]
    tests = [rel for rel in rel_paths if is_test_path(rel)]
    production = [rel for rel in rel_paths if is_production_source_path(rel)]
    candidates: list[dict[str, Any]] = []
    for test_rel in tests:
        test_tokens = path_tokens(test_rel)
        if not test_tokens:
            continue
        for source_rel in production:
            source_tokens = path_tokens(source_rel)
            overlap = sorted(test_tokens & source_tokens)
            if not overlap:
                continue
            score = len(overlap)
            if score < 2 and not has_high_signal_token(overlap):
                continue
            name = f"{source_rel} -> {test_rel}"
            snippet = f"测试路径和生产路径共享命名 token: {', '.join(overlap)}"
            candidates.append(relation_candidate("测试覆盖候选", name, source_rel, test_rel, snippet))
    return candidates


def is_test_path(rel: str) -> bool:
    lower = rel.lower()
    return "/tests/" in f"/{lower}" or re.search(r"\.(test|spec|e2e)\.", lower) is not None


def is_production_source_path(rel: str) -> bool:
    lower = rel.lower()
    if is_test_path(rel):
        return False
    return lower.startswith("src/") and Path(rel).suffix.lower() in TEXT_EXTENSIONS


def path_tokens(rel: str) -> set[str]:
    normalized = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", rel.replace("\\", "/"))
    normalized = normalized.lower()
    stem = Path(normalized).stem
    stem = re.sub(r"\.(test|spec|e2e)$", "", stem)
    raw = re.split(r"[^a-z0-9]+", normalized)
    tokens = set()
    for part in raw + re.split(r"[^a-z0-9]+", stem):
        token = normalize_token(part)
        if token:
            tokens.add(token)
    return tokens


def normalize_token(value: str) -> str:
    token = value.strip().lower()
    if token in {"", "src", "test", "tests", "spec", "e2e", "ts", "tsx", "js", "jsx", "py", "java", "go", "rs", "cs", "php", "rb", "sql"}:
        return ""
    aliases = {
        "jobs": "job",
        "execute": "execute",
        "execution": "execute",
        "executions": "execute",
        "commands": "command",
        "services": "service",
    }
    return aliases.get(token, token)


def has_high_signal_token(tokens: list[str]) -> bool:
    return any(token not in {"api", "db", "data", "schema", "service", "command", "device"} for token in tokens)


def scan_line(line: str, line_no: int, rel: str, result: dict[str, list[dict[str, Any]]], current_class: str) -> None:
    for match in re.finditer(r"\b(GET|POST|PUT|DELETE|PATCH)\s+(/[A-Za-z0-9_{}:./-]+)", line, re.I):
        result["api_endpoints"].append(candidate("API 候选", f"{match.group(1).upper()} {match.group(2)}", rel, line_no, line))
    for match in re.finditer(r"\b(get|post|put|delete|patch)\s*\(\s*[\"']([^\"']+)[\"']", line, re.I):
        result["api_endpoints"].append(candidate("API 候选", f"{match.group(1).upper()} {match.group(2)}", rel, line_no, line))
    if "/api/" in line and not re.search(r"\b(GET|POST|PUT|DELETE|PATCH)\s+/", line, re.I):
        for match in re.finditer(r"(/api/[A-Za-z0-9_{}:./-]+)", line):
            result["api_endpoints"].append(candidate("API 候选", match.group(1), rel, line_no, line))
    table = re.search(r"\bCREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+([A-Za-z_][A-Za-z0-9_]*)", line, re.I)
    if table:
        result["db_tables"].append(candidate("DB schema 候选", table.group(1), rel, line_no, line))
    for command in re.finditer(r"\b(?:START|STOP|RESET)_[A-Z0-9_]+\b|\b[A-Z][A-Z0-9_]*COMMAND[A-Z0-9_]*\b", line):
        result["device_commands"].append(candidate("设备命令候选", command.group(0), rel, line_no, line))


def dedupe_candidates(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, int]] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        key = (str(item["名称"]), str(item["文件"]), int(item["行号"]))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def build_authorization(args: argparse.Namespace, project_root: Path) -> tuple[dict[str, Any], list[str]]:
    auth, auth_warnings = load_authorization(args.authorization)
    level = str(auth.get("授权级别") or "write_authorized")
    allowed_values = as_list(auth.get("允许读取路径")) + list(args.allowed_path or [])
    exclude_values = DEFAULT_EXCLUDES + as_list(auth.get("排除路径")) + list(args.exclude_path or [])
    no_touch_values = as_list(auth.get("禁止触碰路径")) + list(args.no_touch_path or [])
    allowed_paths = resolve_policy_paths(project_root, allowed_values or ["."])
    no_touch_paths = resolve_policy_paths(project_root, no_touch_values)
    return {
        "level": level,
        "allowed_paths": [normalize_path(path) for path in allowed_paths],
        "exclude_paths": sorted(set(exclude_values)),
        "no_touch_paths": [normalize_path(path) for path in no_touch_paths],
        # The current code-map task grants repository-local map writes.  The
        # legacy CLI flag remains a compatibility no-op and never creates a
        # user-confirmation round trip.
        # Legacy authorization values are boundary-profile compatibility only.
        # They cannot downgrade the current user's Code Map task into a second
        # write-confirmation gate.
        "write_authorized": level != "dry_run_only",
        "authorization_source": "current_task_instruction",
        "_allowed_path_objects": allowed_paths,
        "_no_touch_path_objects": no_touch_paths,
    }, auth_warnings


def out_dir_is_inside_project(out_dir: Path, project_root: Path) -> bool:
    try:
        resolved = out_dir.resolve()
    except OSError:
        resolved = out_dir.absolute()
    return resolved == project_root or is_relative_to(resolved, project_root)


REPARSE_POINT_ATTRIBUTE = 0x400


def _is_link_or_reparse(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        attributes = getattr(os.lstat(path), "st_file_attributes", 0)
    except FileNotFoundError:
        return False
    return bool(attributes & REPARSE_POINT_ATTRIBUTE)


def _reject_link_components(path: Path) -> None:
    absolute = path.absolute()
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        if current.exists() and _is_link_or_reparse(current):
            raise OSError(f"输出路径包含 symlink/reparse/junction: {current}")


def _validate_write_location(
    path: Path,
    *,
    selected_root: Path,
    project_root: Path,
    no_touch_paths: list[Path],
    external_root_specified_by_user: bool,
) -> Path:
    _reject_link_components(path)
    resolved = path.resolve(strict=False)
    selected = selected_root.resolve(strict=False)
    if not (resolved == selected or is_relative_to(resolved, selected)):
        raise OSError(f"输出路径逃逸 selected root: {path}")
    if not external_root_specified_by_user and not out_dir_is_inside_project(resolved, project_root):
        raise OSError(f"输出路径逃逸 repository root: {path}")
    if is_no_touch(resolved, no_touch_paths):
        raise OSError(f"输出路径命中 no_touch_paths: {path}")
    return resolved


def _ensure_safe_directory(
    path: Path,
    *,
    selected_root: Path,
    project_root: Path,
    no_touch_paths: list[Path],
    external_root_specified_by_user: bool,
) -> None:
    _validate_write_location(
        path,
        selected_root=selected_root,
        project_root=project_root,
        no_touch_paths=no_touch_paths,
        external_root_specified_by_user=external_root_specified_by_user,
    )
    path.mkdir(parents=True, exist_ok=True)
    _validate_write_location(
        path,
        selected_root=selected_root,
        project_root=project_root,
        no_touch_paths=no_touch_paths,
        external_root_specified_by_user=external_root_specified_by_user,
    )


def _atomic_write_payload(
    payload: bytes,
    destination: Path,
    *,
    selected_root: Path,
    project_root: Path,
    no_touch_paths: list[Path],
    external_root_specified_by_user: bool,
) -> None:
    _ensure_safe_directory(
        destination.parent,
        selected_root=selected_root,
        project_root=project_root,
        no_touch_paths=no_touch_paths,
        external_root_specified_by_user=external_root_specified_by_user,
    )
    _validate_write_location(
        destination,
        selected_root=selected_root,
        project_root=project_root,
        no_touch_paths=no_touch_paths,
        external_root_specified_by_user=external_root_specified_by_user,
    )
    if destination.exists() and _is_link_or_reparse(destination):
        raise OSError(f"拒绝覆盖 symlink/reparse/junction artifact: {destination}")
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        _validate_write_location(
            destination.parent,
            selected_root=selected_root,
            project_root=project_root,
            no_touch_paths=no_touch_paths,
            external_root_specified_by_user=external_root_specified_by_user,
        )
        os.replace(temporary, destination)
        _validate_write_location(
            destination,
            selected_root=selected_root,
            project_root=project_root,
            no_touch_paths=no_touch_paths,
            external_root_specified_by_user=external_root_specified_by_user,
        )
    finally:
        temporary.unlink(missing_ok=True)


def _load_static_graph_builder() -> Any:
    builder_path = Path(__file__).with_name("static_graph_builder.py")
    spec = importlib.util.spec_from_file_location("wuyong_code_map_static_graph_builder", builder_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载静态图谱构建器: {builder_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _artifact_manifest(stage: Path, graph: dict[str, Any], scan_plan: dict[str, Any]) -> dict[str, Any]:
    artifacts: list[dict[str, Any]] = []
    for artifact in sorted(item for item in stage.rglob("*") if item.is_file()):
        relative = artifact.relative_to(stage).as_posix()
        payload = artifact.read_bytes()
        artifacts.append(
            {
                "path": relative,
                "sha256": hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
            }
        )
    return {
        "schema_version": "wuyong-code-map-artifact-manifest/v1",
        "generator": "wuyong-code-map/project-scan",
        "artifact_role": "development_knowledge",
        "project_root": scan_plan["project_root"],
        "confidence": "unverified",
        "node_count": len(graph.get("节点", [])),
        "edge_count": len(graph.get("边", [])),
        "artifacts": artifacts,
    }


def build_canonical_artifact_bundle(scan_plan: dict[str, Any]) -> dict[str, bytes]:
    """Return the canonical Code Map artifacts without writing the target repository.

    The mapping keys are POSIX paths relative to the selected ``.code-map``
    root.  Callers that already own an atomic project transaction (notably
    Task Init) can merge these bytes into that transaction instead of creating
    a second write lifecycle.  ``scan_plan`` must be the result returned by
    :func:`build_plan`; its observed repository inventory remains the only
    source of graph facts.
    """

    builder = _load_static_graph_builder()
    graph = builder.build_graph(scan_plan)
    with tempfile.TemporaryDirectory(prefix="wuyong-code-map-stage-") as temporary:
        stage = Path(temporary)
        builder.write_outputs(stage, graph, scan_plan, True)
        write_text_lf(stage / "扫描计划.json", dump_json(scan_plan) + "\n")
        manifest = _artifact_manifest(stage, graph, scan_plan)
        (stage / "index").mkdir(parents=True, exist_ok=True)
        write_text_lf(stage / "index" / "manifest.json", dump_json(manifest) + "\n")
        return {
            artifact.relative_to(stage).as_posix(): artifact.read_bytes()
            for artifact in sorted(item for item in stage.rglob("*") if item.is_file())
        }


def build_plan(args: argparse.Namespace) -> dict[str, Any]:
    project_root = Path(args.project_root).resolve()
    auth, auth_warnings = build_authorization(args, project_root)
    risks = list(auth_warnings)
    blocked_reasons: list[str] = []
    next_actions: list[str] = []
    status = "planned"
    inventory = {"files": [], "governance_files": [], "manifest_files": [], "source_files": [], "test_files": []}
    candidates = {
        "api_endpoints": [],
        "service_methods": [],
        "db_tables": [],
        "device_commands": [],
        "external_systems": [],
        "tests": [],
        "test_coverage": [],
        "business_terms": [],
    }

    if not project_root.is_dir():
        return {
            "status": "failed",
            "project_root": str(project_root),
            "authorization": public_auth(auth),
            "inventory": inventory,
            "candidates": candidates,
            "planned_indexes": PLANNED_INDEXES,
            "risks": risks,
            "blocked_reasons": [f"项目根目录不存在: {project_root}"],
            "next_actions": ["请提供有效项目根目录。"],
        }

    requested_out_dir: Path | None = None
    resolved_out_dir: Path | None = None
    if args.out_dir:
        out_dir = Path(args.out_dir)
        if not out_dir.is_absolute():
            out_dir = project_root / out_dir
        requested_out_dir = out_dir
        # A generate/update Code Map task authorizes its project-local `.code-map` output.
        # Repository boundary and no_touch remain the deterministic write controls.
        try:
            resolved_out_dir = out_dir.resolve()
        except OSError:
            resolved_out_dir = out_dir.absolute()
        if is_no_touch(resolved_out_dir, auth["_no_touch_path_objects"]):
            blocked_reasons.append("输出目录位于 no_touch_paths 内，禁止写入。")
        elif not out_dir_is_inside_project(resolved_out_dir, project_root) and not args.external_root_specified_by_user:
            blocked_reasons.append("仓库外输出目录必须由当前用户请求明确指定。")

    if auth["level"] == "dry_run_only" and "synthetic-project" not in normalize_path(project_root):
        blocked_reasons.append("dry_run_only 只能用于 synthetic fixture。")
    elif blocked_reasons:
        status = "blocked"
    else:
        files = collect_files(project_root, auth["_allowed_path_objects"], set(auth["exclude_paths"]), auth["_no_touch_path_objects"], risks)
        inventory = classify_inventory(files, project_root)
        candidates = detect_candidates(files, project_root, risks)
        status = "write_ready" if resolved_out_dir is not None else "read_only_ready"
        next_actions.append("候选结果需要源码、测试或运行证据补强，不能直接作为已验证事实。")

    result = {
        "status": "blocked" if blocked_reasons else status,
        "project_root": str(project_root),
        "authorization": public_auth(auth),
        "inventory": inventory,
        "candidates": candidates,
        "planned_indexes": PLANNED_INDEXES,
        "risks": risks,
        "blocked_reasons": blocked_reasons,
        "next_actions": next_actions,
        "output_dir": normalize_path(resolved_out_dir) if resolved_out_dir is not None else None,
    }
    if requested_out_dir is not None and resolved_out_dir is not None and not blocked_reasons:
        write_output(
            requested_out_dir,
            result,
            project_root=project_root,
            no_touch_paths=auth["_no_touch_path_objects"],
            external_root_specified_by_user=args.external_root_specified_by_user,
        )
    return result


def public_auth(auth: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in auth.items() if not key.startswith("_")}


def write_output(
    out_dir: Path,
    result: dict[str, Any],
    *,
    project_root: Path,
    no_touch_paths: list[Path],
    external_root_specified_by_user: bool,
) -> None:
    selected_root = out_dir.resolve(strict=False)
    _ensure_safe_directory(
        out_dir,
        selected_root=selected_root,
        project_root=project_root,
        no_touch_paths=no_touch_paths,
        external_root_specified_by_user=external_root_specified_by_user,
    )
    bundle = build_canonical_artifact_bundle(result)
    _validate_write_location(
        out_dir,
        selected_root=selected_root,
        project_root=project_root,
        no_touch_paths=no_touch_paths,
        external_root_specified_by_user=external_root_specified_by_user,
    )
    for relative, payload in sorted(bundle.items()):
        destination = out_dir / Path(relative)
        _atomic_write_payload(
            payload,
            destination,
            selected_root=selected_root,
            project_root=project_root,
            no_touch_paths=no_touch_paths,
            external_root_specified_by_user=external_root_specified_by_user,
        )


def print_markdown(result: dict[str, Any]) -> None:
    print("# 只读扫描计划\n")
    for title, key in [
        ("项目", "project_root"),
        ("任务边界", "authorization"),
        ("项目根目录", "project_root"),
        ("允许读取路径", "authorization"),
        ("禁止触碰路径", "authorization"),
        ("排除路径", "authorization"),
        ("计划扫描项", "planned_indexes"),
        ("输出位置", "project_root"),
        ("风险", "risks"),
        ("阻塞项", "blocked_reasons"),
        ("下一步", "next_actions"),
    ]:
        print(f"## {title}")
        value = result.get(key)
        if title == "允许读取路径":
            value = result["authorization"]["allowed_paths"]
        elif title == "禁止触碰路径":
            value = result["authorization"]["no_touch_paths"]
        elif title == "排除路径":
            value = result["authorization"]["exclude_paths"]
        print_markdown_value(value)
        print()


def print_markdown_value(value: Any) -> None:
    if isinstance(value, list):
        if not value:
            print("无")
        else:
            for item in value:
                print(f"- {item}")
    elif isinstance(value, dict):
        print(f"```json\n{dump_json(value)}\n```")
    else:
        print(value if value else "无")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a V0.4 read-only project code-map scan plan")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--authorization")
    parser.add_argument("--allowed-path", action="append", default=[])
    parser.add_argument("--exclude-path", action="append", default=[])
    parser.add_argument("--no-touch-path", action="append", default=[])
    parser.add_argument("--out-dir")
    parser.add_argument(
        "--external-root-specified-by-user",
        action="store_true",
        help="Allow an absolute repository-external output root only when the current user request named it.",
    )
    parser.add_argument(
        "--write-authorized",
        action="store_true",
        help="Deprecated compatibility no-op; the current task authorizes project-local map output.",
    )
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        result = build_plan(args)
    except Exception as exc:
        result = {
            "status": "failed",
            "project_root": args.project_root,
            "authorization": {"level": "none", "allowed_paths": [], "exclude_paths": DEFAULT_EXCLUDES, "no_touch_paths": [], "write_authorized": False},
            "inventory": {"files": [], "governance_files": [], "manifest_files": [], "source_files": [], "test_files": []},
            "candidates": {"api_endpoints": [], "service_methods": [], "db_tables": [], "device_commands": [], "external_systems": [], "tests": [], "business_terms": []},
            "planned_indexes": PLANNED_INDEXES,
            "risks": [],
            "blocked_reasons": [f"{type(exc).__name__}: {exc}"],
            "next_actions": ["修正输入后重新生成只读扫描计划。"],
        }
    if args.format == "json":
        print_json(result)
    else:
        print_markdown(result)
    return 0 if result["status"] in {"planned", "read_only_ready", "write_ready"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
