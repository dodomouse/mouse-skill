"""Original offline CLI-Anything operations over pinned upstream resources.

This package builds real Python-backend harnesses. It neither grants execution
authorization nor implements the existing production Host sandbox/verifier audit.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
from importlib.machinery import SourceFileLoader
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import types

ROOT = Path(__file__).resolve().parent
COMMIT = "34f519533bc175d2fe287ab8316b0dd99bb9cc43"
MAX_TEXT = 512 * 1024
MAX_OUTPUT = 256 * 1024
MAX_ACTIONS = 32
NAME = re.compile(r"[a-z][a-z0-9_]{0,47}\Z")
REQUIRED = {
    "vendor/LICENSE", "vendor/upstream-skill.md", "vendor/references/HARNESS.md",
    "vendor/references/docs/PREVIEW_PROTOCOL.md", "vendor/scripts/templates/SKILL.md.template",
    *("vendor/references/commands/" + n + ".md" for n in ("cli-anything", "refine", "test", "validate", "list")),
    *("vendor/references/guides/" + n + ".md" for n in (
        "auto-save-dry-run", "filter-translation", "mcp-backend", "preview-methodology",
        "pypi-publishing", "session-locking", "skill-generation", "timecode-precision")),
    *("vendor/scripts/" + n + ".py.source" for n in ("repl_skin", "preview_bundle", "skill_generator")),
}


class OperationError(ValueError):
    pass


def _read(path: Path, limit: int = MAX_TEXT) -> str:
    if not path.is_file() or path.stat().st_size > limit:
        raise OperationError("Missing file or byte budget exceeded: " + str(path))
    try:
        return path.read_bytes().decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise OperationError("Expected strict UTF-8: " + str(path)) from exc


def _bound(root: Path, value, *, exists=False) -> Path:
    root = root.resolve(strict=True)
    if not isinstance(value, (str, os.PathLike)):
        raise OperationError("Expected a local path")
    raw = Path(value)
    raw = raw if raw.is_absolute() else root / raw
    # Inspect unresolved components as well as the final resolved boundary.
    cursor = raw.absolute()
    while True:
        if cursor.is_symlink() or (hasattr(cursor, "is_junction") and cursor.is_junction()):
            raise OperationError("Links/reparse paths are not accepted: " + str(cursor))
        if cursor == cursor.parent:
            break
        cursor = cursor.parent
    result = raw.resolve(strict=exists)
    if not result.is_relative_to(root):
        raise OperationError("Path is outside the explicit workspace")
    return result


def verify_resources() -> dict:
    lock = json.loads(_read(ROOT / "upstream.lock.json"))
    upstream = lock.get("upstream", {})
    if (upstream.get("commit") != COMMIT or upstream.get("version") != "0.4.0"
            or upstream.get("license") != "Apache-2.0"
            or upstream.get("repository") != "https://github.com/HKUDS/CLI-Anything"
            or lock.get("digest_policy") != "lf-normalized-utf8"):
        raise OperationError("Unsupported upstream pin or license")
    entries = lock.get("files", [])
    if not isinstance(entries, list) or len(entries) != len(REQUIRED):
        raise OperationError("Pinned resource inventory mismatch")
    seen, total = set(), 0
    for entry in entries:
        relative = entry.get("path")
        if relative not in REQUIRED or relative in seen:
            raise OperationError("Invalid/duplicate pinned resource path")
        seen.add(relative)
        path = _bound(ROOT, relative, exists=True)
        if path.stat().st_size > MAX_TEXT:
            raise OperationError("Pinned source byte budget exceeded")
        # get_source is essential for Python resources on protected Windows hosts.
        if relative.endswith(".py.source"):
            source = SourceFileLoader("_verified_cli_anything", str(path)).get_source("_verified_cli_anything")
        else:
            source = _read(path)
        if source is None:
            raise OperationError("Unreadable pinned source: " + relative)
        normalized = source.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
        total += len(normalized)
        if (len(normalized) > MAX_TEXT or total > MAX_TEXT
                or hashlib.sha256(normalized).hexdigest() != entry.get("sha256")
                or len(normalized) != entry.get("bytes")):
            raise OperationError("Pinned resource digest/budget mismatch: " + relative)
    if seen != REQUIRED:
        raise OperationError("Pinned resources are incomplete")
    return {"status": "pass", "files": len(seen), "bytes": total, "upstream": upstream,
            "remote_freshness": "unverified", "network_used": False}


def resources(operation: str) -> dict:
    verified = verify_resources()
    mode = "cli-anything" if operation == "build" else operation
    if mode not in ("cli-anything", "refine", "test", "validate", "list"):
        raise OperationError("Unknown operation")
    return {"verification": verified, "operation": operation, "required_reading": [
        str(ROOT / "vendor/upstream-skill.md"), str(ROOT / "vendor/references/HARNESS.md"),
        str(ROOT / ("vendor/references/commands/" + mode + ".md"))],
        "guides": sorted(str(ROOT / p) for p in REQUIRED if "/guides/" in p),
        "path_remapping": {"guides/": "vendor/references/guides/", "scripts/*.py": "vendor/scripts/*.py.source",
                           "docs/PREVIEW_PROTOCOL.md": "vendor/references/docs/PREVIEW_PROTOCOL.md"},
        "execution": "Host model executes full bundled methodology under current task authorization; no installer is run."}


def inventory() -> dict:
    return {"status": "pass", "verification": verify_resources(),
            "operations": {"resources": "Verified full build/refine/test/validate/list methodology for Host execution",
                           "build": "Generate Click/default-REPL harness over explicit real local Python backend functions",
                           "refine": "Add backend actions and samples while preserving existing harness code",
                           "test": "Execute generated real-backend unit/subprocess tests and record passing development results",
                           "validate": "Bounded structural, syntax, namespace and backend-pin diagnostics",
                           "list": "Bounded generated-harness and installed-package discovery"},
            "upstream_code_used": ["skill_generator.extract_cli_metadata", "skill_generator.generate_skill_md",
                                   "ReplSkin", "preview_bundle copied for application-specific preview implementation"],
            "backend_execution": "Explicit mapped target code is required; no mock or replacement backend",
            "production_security_audit": "unverified; requires unchanged canonical Host sandbox/verifier provider path",
            "automatic_installation": False, "automatic_network": False, "arbitrary_app_completion": "Host implementation required"}


def _identifier(value, label):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise OperationError("Invalid " + label + "; use a lowercase public Python identifier")
    return value


def _json(value):
    try:
        rendered = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise OperationError("Expected finite JSON values") from exc
    if len(rendered.encode("utf-8")) > 32 * 1024:
        raise OperationError("Action/sample byte budget exceeded")
    return rendered


def _sample_paths(items):
    if not isinstance(items, dict) or len(items) > 16:
        raise OperationError("Sample files must be a bounded object")
    for name, content in items.items():
        if (not isinstance(name, str) or not name or "\\" in name or ":" in name
                or Path(name).is_absolute() or ".." in Path(name).parts
                or not isinstance(content, str)):
            raise OperationError("Sample files must be relative UTF-8 text paths")


def _actions(value, backend_source):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_ACTIONS:
        raise OperationError("Expected 1..32 explicit backend actions")
    tree = ast.parse(backend_source)
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    names = set()
    for action in value:
        if not isinstance(action, dict):
            raise OperationError("Action must be an object")
        name = _identifier(action.get("name"), "action name")
        function = _identifier(action.get("function"), "backend function")
        if name in names or function not in functions:
            raise OperationError("Duplicate action or missing real backend function")
        names.add(name)
        arguments = action.get("arguments")
        if not isinstance(arguments, list) or len(arguments) > 12:
            raise OperationError("Expected at most 12 explicitly typed arguments")
        argnames = []
        for argument in arguments:
            if not isinstance(argument, dict):
                raise OperationError("Argument definition must be an object")
            argnames.append(_identifier(argument.get("name"), "argument"))
            if argument.get("type") not in ("str", "int", "float", "bool"):
                raise OperationError("Unsupported argument type")
        declared = functions[function].args
        available = [a.arg for a in declared.args + declared.kwonlyargs]
        required = [a.arg for a in declared.args[:len(declared.args) - len(declared.defaults)]]
        required += [a.arg for a, default in zip(declared.kwonlyargs, declared.kw_defaults) if default is None]
        if (declared.posonlyargs or len(set(argnames)) != len(argnames)
                or not set(argnames).issubset(available) or not set(required).issubset(argnames)):
            raise OperationError("Action arguments do not match the real backend signature")
        sample = action.get("sample")
        if (not isinstance(sample, dict) or "expected" not in sample
                or not isinstance(sample.get("arguments"), dict) or set(sample["arguments"]) != set(argnames)):
            raise OperationError("Each action requires a complete sample and expected JSON output")
        for argument in arguments:
            actual = sample["arguments"][argument["name"]]
            kind = argument["type"]
            if ((kind == "str" and not isinstance(actual, str))
                    or (kind == "int" and type(actual) is not int)
                    or (kind == "float" and type(actual) not in (int, float))
                    or (kind == "bool" and type(actual) is not bool)):
                raise OperationError("Sample argument type mismatch")
        _sample_paths(sample.get("files", {})); _sample_paths(sample.get("output_files", {}))
        _json(action)
    return value


def _module(name, path):
    source = SourceFileLoader(name, str(path)).get_source(name)
    module = types.ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _documentation(config):
    name = config["name"]
    lines = ["# " + name + " CLI", "", config["description"], "", "## Required real backend", "",
             "The required target Python source is `" + config["backend"] + "`; its SHA-256 is pinned.",
             "Backend absence/change is an error. No backend behavior is reimplemented.", "",
             "## Installation and usage", "", "No install is performed. Click must already be available.",
             "For development put agent-harness on PYTHONPATH, then run:", "",
             "`python -m cli_anything." + name + " --help`", "",
             "The default command starts the upstream shared REPL, with task-local history.", "",
             "## Command reference and examples", ""]
    for action in config["actions"]:
        options = " ".join("--" + a["name"].replace("_", "-") + " <" + a["type"] + ">" for a in action["arguments"])
        lines += ["`--json ops " + action["name"] + " " + options + "`", "", action.get("description", "Calls " + action["function"]), ""]
    lines += ["## Verification boundaries", "", "Development tests exercise each declared sample against the real backend.",
              "Installed CLI release validation requires CLI_ANYTHING_FORCE_INSTALLED=1; no installation is automatic.",
              "This explicit-action adapter is not a complete arbitrary-app harness. Source analysis, domain/session/preview",
              "implementation and application-specific coverage use the complete bundled upstream methodology.",
              "Production security audit, Host sandbox, GUI round trip and broad application coverage are unverified.",
              "Do not execute unknown target code without the task's normal authorization and Host protections.", ""]
    return "\n".join(lines)


def _skills(harness, config):
    # The actual pinned upstream metadata extractor and renderer are executed.
    module = _module("_wuyong_pinned_skill_generator", ROOT / "vendor/scripts/skill_generator.py.source")
    metadata = module.extract_cli_metadata(str(harness))
    metadata.skill_name = "cli-anything-" + config["name"].replace("_", "-")
    metadata.command_groups = [module.CommandGroup("ops", "Real backend actions", [
        module.CommandInfo(a["name"], a.get("description", "Calls " + a["function"])) for a in config["actions"]])]
    try:
        import jinja2  # noqa: F401
    except ImportError:
        content = "---\nname: " + metadata.skill_name + "\ndescription: " + json.dumps(config["description"]) + "\n---\n\n" + _documentation(config)
    else:
        content = module.generate_skill_md(metadata, str(ROOT / "templates/harness-skill.md.template"))
    packaged = harness / "cli_anything" / config["name"] / "skills/SKILL.md"
    canonical = harness / "skills" / metadata.skill_name / "SKILL.md"
    for path in (canonical, packaged):
        _bound(harness, path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return [str(canonical), str(packaged)]


def build(workspace, output, spec) -> dict:
    verified = verify_resources()
    workspace = Path(workspace).resolve(strict=True)
    output = _bound(workspace, output)
    if output.exists():
        raise OperationError("Build output must not already exist; no overwrite is performed")
    if not isinstance(spec, dict):
        raise OperationError("Build specification must be an object")
    name = _identifier(spec.get("name"), "software name")
    backend = _bound(workspace, spec.get("backend", ""), exists=True)
    backend_source = _read(backend)
    description = spec.get("description", "Explicit CLI over the real " + name + " Python backend.")
    if not isinstance(description, str) or not 1 <= len(description) <= 1000:
        raise OperationError("Description must contain 1..1000 characters")
    actions = _actions(spec.get("actions"), backend_source)
    harness = output / "agent-harness"
    config = {"schema_version": "wuyong-python-harness/v1", "name": name, "description": description,
              "backend": os.path.relpath(backend, harness), "backend_sha256": hashlib.sha256(backend.read_bytes()).hexdigest(),
              "actions": actions, "upstream_commit": COMMIT, "production_security_audit": "unverified"}
    if len(json.dumps(config, ensure_ascii=False).encode("utf-8")) > MAX_TEXT // 2:
        raise OperationError("Combined harness manifest byte budget exceeded")
    package = harness / "cli_anything" / name
    # Plan precedes test creation, and names precise evidence rather than simulated coverage.
    _write(package / "tests/TEST.md", "# Test plan\n\nPart 1: configuration and unknown-action unit tests; subprocess help and every declared real-backend sample.\nVerify exact JSON output and declared real text files. No substitute backend.\n\nPart 2: results have not run. Installed release, GUI round trip and production safety audit are unverified.\n")
    for relative in ("__init__.py", "core/__init__.py", "utils/__init__.py", "tests/__init__.py"):
        _write(package / relative, '"""Generated CLI package."""\n')
    for template, relative in (("backend.py.template", "core/backend.py"), ("cli.py.template", name + "_cli.py"),
                               ("test_core.py.template", "tests/test_core.py"), ("test_full_e2e.py.template", "tests/test_full_e2e.py")):
        content = _read(ROOT / "templates" / template).replace("__SOFTWARE_DASH__", name.replace("_", "-")).replace("__SOFTWARE__", name)
        _write(package / relative, content)
    _write(package / "__main__.py", "from cli_anything." + name + "." + name + "_cli import main\nmain()\n")
    _write(package / "operations.json", json.dumps(config, ensure_ascii=False, indent=2) + "\n")
    _write(package / "README.md", _documentation(config))
    for source, relative in (("repl_skin", "utils/repl_skin.py"), ("preview_bundle", "utils/preview_bundle.py")):
        _write(package / relative, _read(ROOT / ("vendor/scripts/" + source + ".py.source")))
    _write(harness / "LICENSE.cli-anything", _read(ROOT / "vendor/LICENSE"))
    _write(harness / "UPSTREAM.md", "CLI-Anything 0.4.0, commit " + COMMIT + "; Apache-2.0.\nThe copied ReplSkin/preview utility are unchanged upstream source. Other adapter code is original Mouse Skill integration.\n")
    setup = ("from setuptools import setup, find_namespace_packages\nsetup(name=" + repr("cli-anything-" + name.replace("_", "-")) +
             ", version='0.1.0', packages=find_namespace_packages(include=['cli_anything.*']), "
             "install_requires=['click>=8'], python_requires='>=3.10', package_data={" + repr("cli_anything." + name) +
             ": ['skills/*.md', 'operations.json']}, entry_points={'console_scripts': [" +
             repr("cli-anything-" + name.replace("_", "-") + "=cli_anything." + name + "." + name + "_cli:main") + "]})\n")
    _write(harness / "setup.py", setup)
    _write(harness / (name.upper() + ".md"), "# Target architecture and command map\n\n" + _documentation(config) +
           "\nBackend mapping is explicit, not inferred semantic completeness. This adapter does not create session state or a renderer.\n")
    skills = _skills(harness, config)
    return {"status": "partial", "development_harness": str(harness), "skills": skills, "actions": len(actions),
            "resource_verification": verified, "backend_executed": False, "production_ready": False,
            "production_security_audit": "unverified", "installed_release": "unverified"}


def _harness(workspace, path):
    workspace = Path(workspace).resolve(strict=True)
    harness = _bound(workspace, path, exists=True)
    packages = _bound(workspace, harness / "cli_anything", exists=True)
    if not packages.is_dir():
        raise OperationError("No cli_anything namespace in harness")
    candidates = [p for p in packages.iterdir() if p.is_dir() and (p / "operations.json").is_file()]
    if len(candidates) != 1:
        raise OperationError("Expected one explicit-action integration harness")
    package = _bound(workspace, candidates[0], exists=True)
    config = json.loads(_read(_bound(workspace, package / "operations.json", exists=True)))
    if config.get("name") != package.name or config.get("schema_version") != "wuyong-python-harness/v1":
        raise OperationError("Unsupported harness manifest")
    _identifier(config["name"], "software name")
    return workspace, harness, package, config


def refine(workspace, path, actions) -> dict:
    verify_resources()
    workspace, harness, package, config = _harness(workspace, path)
    backend = _bound(workspace, harness / config["backend"], exists=True)
    if hashlib.sha256(backend.read_bytes()).hexdigest() != config["backend_sha256"]:
        raise OperationError("Backend changed; review source before building a new pinned harness")
    _actions(actions, _read(backend))
    current = {a["name"] for a in config["actions"]}
    if current.intersection(a["name"] for a in actions):
        raise OperationError("Refine is additive; existing commands cannot be replaced")
    combined = _actions(config["actions"] + actions, _read(backend))
    config["actions"] = combined
    if len(json.dumps(config, ensure_ascii=False).encode("utf-8")) > MAX_TEXT // 2:
        raise OperationError("Combined harness manifest byte budget exceeded")
    readme = _bound(workspace, package / "README.md", exists=True)
    plan = _bound(workspace, package / "tests/TEST.md", exists=True)
    for skill in (package / "skills/SKILL.md", harness / "skills" / ("cli-anything-" + config["name"].replace("_", "-")) / "SKILL.md"):
        _bound(harness, skill)
    addition = "\n## Added operations\n\n" + _documentation({**config, "actions": actions})
    if len((_read(readme) + addition).encode("utf-8")) > MAX_TEXT or len(_read(plan).encode("utf-8")) > MAX_TEXT - 2048:
        raise OperationError("Refinement documentation byte budget exceeded")
    # No source/code rewrite: dynamic commands and tests consume this inventory.
    manifest = package / "operations.json"
    manifest.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with readme.open("a", encoding="utf-8") as handle:
        handle.write(addition)
    with plan.open("a", encoding="utf-8") as handle:
        handle.write("\nRefinement plan: add real-backend sample coverage for " + ", ".join(a["name"] for a in actions) + "; results pending.\n")
    return {"status": "partial", "added": [a["name"] for a in actions], "actions": len(combined),
            "skills": _skills(harness, config), "backend_executed": False, "tests": "unverified",
            "production_security_audit": "unverified"}


def validate(workspace, path) -> dict:
    verify_resources()
    workspace, harness, package, config = _harness(workspace, path)
    findings, inspected = [], 0
    for directory, dirs, files in os.walk(harness, followlinks=False):
        if len(dirs) + len(files) > 200:
            raise OperationError("Harness entry budget exceeded")
        for name in dirs + files:
            _bound(workspace, Path(directory) / name, exists=True)
        for name in files:
            inspected += 1
            if inspected > 200:
                raise OperationError("Harness file budget exceeded")
            if name.endswith(".py"):
                file = Path(directory) / name
                try:
                    source = SourceFileLoader("_cli_harness_syntax", str(file)).get_source("_cli_harness_syntax")
                    if source is None or len(source.encode("utf-8")) > MAX_TEXT:
                        raise OperationError("Harness Python source byte budget exceeded")
                    ast.parse(source, filename=str(file))
                except SyntaxError as exc:
                    findings.append({"file": str(file), "message": "Python syntax: " + str(exc)})
    required = [harness / "setup.py", package / "README.md", package / "__main__.py", package / "__init__.py",
                package / (config["name"] + "_cli.py"), package / "core/backend.py", package / "utils/repl_skin.py",
                package / "tests/TEST.md", package / "tests/test_core.py", package / "tests/test_full_e2e.py",
                package / "skills/SKILL.md", harness / "skills" / ("cli-anything-" + config["name"].replace("_", "-")) / "SKILL.md"]
    findings += [{"file": str(p), "message": "Required file absent"} for p in required if not p.is_file()]
    if (harness / "cli_anything/__init__.py").exists():
        findings.append({"message": "Top-level cli_anything must remain a namespace package"})
    setup = _read(harness / "setup.py")
    if "find_namespace_packages" not in setup or "console_scripts" not in setup:
        findings.append({"message": "Namespace packaging/console entry point missing"})
    backend = _bound(workspace, harness / config["backend"], exists=True)
    _actions(config["actions"], _read(backend))
    if hashlib.sha256(backend.read_bytes()).hexdigest() != config["backend_sha256"]:
        findings.append({"message": "Required backend differs from pinned source"})
    return {"status": "blocked" if findings else "partial", "structural_status": "blocked" if findings else "pass",
            "findings": findings, "files_inspected": inspected, "backend_executed": False,
            "coverage": "bounded structure, Python syntax, explicit mapping, namespace and pinned target source",
            "full_upstream_methodology": "requires Host application-specific review", "installed_release": "unverified",
            "production_security_audit": "unverified", "production_ready": False}


def _run(command, cwd, environment, timeout):
    process = subprocess.Popen(command, cwd=cwd, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    output = bytearray()
    exceeded = threading.Event()
    def collect():
        while True:
            chunk = process.stdout.read(4096)
            if not chunk:
                break
            if len(output) + len(chunk) > MAX_OUTPUT:
                output.extend(chunk[:MAX_OUTPUT - len(output)])
                exceeded.set()
                process.kill()
                break
            output.extend(chunk)
    reader = threading.Thread(target=collect, daemon=True)
    reader.start()
    timed_out = False
    try:
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        returncode = process.wait()
    reader.join(timeout=2)
    if not reader.is_alive():
        process.stdout.close()
    return {"returncode": returncode, "output": output.decode("utf-8", errors="replace"),
            "truncated": exceeded.is_set() or reader.is_alive(), "timed_out": timed_out}


def test(workspace, path, timeout=60) -> dict:
    if not isinstance(timeout, int) or not 1 <= timeout <= 120:
        raise OperationError("Test timeout must be 1..120 seconds")
    structural = validate(workspace, path)
    if structural["structural_status"] != "pass":
        return {"status": "blocked", "validation": structural, "backend_executed": False}
    workspace, harness, package, config = _harness(workspace, path)
    environment = os.environ.copy()
    environment.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONPATH=str(harness))
    command = [sys.executable, "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", str(package / "tests"), "-p", "test_*.py", "-v"]
    result = _run(command, str(harness), environment, timeout)
    summaries = list(re.finditer(r"(?m)^(OK|FAILED)(?: \([^\n]*\))?\r?$", result["output"]))
    summary = summaries[-1].group(0) if summaries else ""
    counts = re.findall(r"(?m)^Ran (\d+) tests? in ", result["output"])
    skipped = re.search(r"skipped=(\d+)", summary)
    skipped_count = int(skipped.group(1)) if skipped else 0
    success = (result["returncode"] == 0 and not result["timed_out"] and not result["truncated"]
               and summary.startswith("OK") and counts and int(counts[-1]) > 0)
    if success:
        plan = _bound(workspace, package / "tests/TEST.md", exists=True)
        previous = _read(plan)
        addition = "\n## Development test results\n\n```text\n" + result["output"] + "\n```\nInstalled release readiness and production security audit remain unverified.\n"
        if len((previous + addition).encode("utf-8")) > MAX_TEXT:
            raise OperationError("TEST.md result history byte budget exceeded")
        plan.write_text(previous + addition, encoding="utf-8")
    return {"status": "partial" if success else "blocked", "development_tests": "pass" if success else "blocked",
            "command": command, "tests_run": int(counts[-1]) if counts else 0, "skipped_count": skipped_count,
            **result, "oracle_type": "real_backend_assertions_and_exit_code", "backend_execution_requested": True,
            "security_boundary": "ordinary task-authorized local code execution; timeout kills the direct runner, not a kernel process-tree sandbox; no production audit",
            "installed_release": "unverified", "production_security_audit": "unverified", "production_ready": False}


def list_harnesses(workspace, path=".", depth=4):
    verify_resources()
    if not isinstance(depth, int) or not 0 <= depth <= 8:
        raise OperationError("Discovery depth must be 0..8")
    workspace = Path(workspace).resolve(strict=True)
    base = _bound(workspace, path, exists=True)
    found, visited, truncated = [], 0, False
    for directory, dirs, files in os.walk(base, followlinks=False):
        visited += 1
        if visited > 1000 or len(found) >= 100:
            truncated = True; break
        current = Path(directory)
        dirs[:] = [d for d in sorted(dirs) if d not in (".git", "__pycache__", ".venv")
                   and not (current / d).is_symlink()
                   and not (hasattr(current / d, "is_junction") and (current / d).is_junction())]
        level = len(current.relative_to(base).parts)
        if current.name == "agent-harness" and level <= depth + 1 and (current / "cli_anything").is_dir():
            for package in (current / "cli_anything").iterdir():
                _bound(workspace, package, exists=True)
                if package.is_dir() and (package / "__init__.py").is_file():
                    found.append({"name": package.name, "status": "generated", "path": str(current)})
            dirs[:] = []
        elif level > depth:
            dirs[:] = []
    installed = []
    for index, distribution in enumerate(importlib.metadata.distributions()):
        if index >= 1000:
            truncated = True; break
        name = distribution.metadata.get("Name", "")
        if name.startswith("cli-anything-"):
            installed.append({"name": name, "version": distribution.version, "executable": shutil.which(name)})
            if len(installed) >= 100:
                truncated = True; break
    return {"status": "pass", "generated": found, "installed": installed, "directories_inspected": min(visited, 1000),
            "truncated": truncated, "network_used": False, "backend_executed": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default=".")
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("verify")
    commands.add_parser("inventory")
    reading = commands.add_parser("resources"); reading.add_argument("mode", choices=["build", "refine", "test", "validate", "list"])
    builder = commands.add_parser("build"); builder.add_argument("--spec", required=True); builder.add_argument("--output", required=True)
    refiner = commands.add_parser("refine"); refiner.add_argument("harness"); refiner.add_argument("--actions", required=True)
    for name in ("validate", "test"):
        command = commands.add_parser(name); command.add_argument("harness")
    listing = commands.add_parser("list"); listing.add_argument("--path", default="."); listing.add_argument("--depth", type=int, default=4)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        workspace = Path(args.workspace).resolve(strict=True)
        if args.operation == "verify": result = verify_resources()
        elif args.operation == "inventory": result = inventory()
        elif args.operation == "resources": result = resources(args.mode)
        elif args.operation == "build": result = build(workspace, args.output, json.loads(_read(_bound(workspace, args.spec, exists=True))))
        elif args.operation == "refine": result = refine(workspace, args.harness, json.loads(_read(_bound(workspace, args.actions, exists=True))))
        elif args.operation == "validate": result = validate(workspace, args.harness)
        elif args.operation == "test": result = test(workspace, args.harness)
        else: result = list_harnesses(workspace, args.path, args.depth)
    except (OSError, ValueError, TypeError, KeyError, SyntaxError) as exc:
        result = {"status": "blocked", "error": str(exc), "production_security_audit": "unverified"}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
