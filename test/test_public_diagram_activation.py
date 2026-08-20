#!/usr/bin/env python3
"""Public Wizard-to-diagram activation closure tests."""

from __future__ import annotations

import json
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]
WIZARD_ROOT = ROOT / "wuyong-task-wizard"
BRIDGE = WIZARD_ROOT / "scripts" / "diagram_activation_bridge.py"
FAKE_ARCHIFY = (
    WIZARD_ROOT
    / "internal-modules"
    / "wuyong-diagram-designer"
    / "selftests"
    / "fixtures"
    / "fake_archify.py"
)
RESULT_SCHEMA = (
    WIZARD_ROOT
    / "internal-modules"
    / "wuyong-diagram-designer"
    / "templates"
    / "diagram-result.schema.json"
)
CONTEXT_POINTERS = ROOT / "registry" / "context-pointers.json"


def load_bridge_module() -> object:
    spec = importlib.util.spec_from_file_location("public_diagram_activation_bridge", BRIDGE)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {BRIDGE}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BRIDGE_MODULE = load_bridge_module()


class PublicDiagramActivationTests(unittest.TestCase):
    def setUp(self) -> None:
        parent = os.environ.get("TEMP") or os.environ.get("TMP")
        self._temporary = tempfile.TemporaryDirectory(
            prefix="public diagram activation ",
            dir=parent,
        )
        self.root = Path(self._temporary.name)
        self.result_validator = Draft202012Validator(
            json.loads(RESULT_SCHEMA.read_text(encoding="utf-8"))
        )

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def environment(self, log_path: Path) -> dict[str, str]:
        runtime = self.root / "process-runtime"
        runtime.mkdir(exist_ok=True)
        environment = dict(os.environ)
        environment.update(
            {
                "FAKE_ARCHIFY_ARGV_LOG": str(log_path),
                "TEMP": str(runtime),
                "TMP": str(runtime),
                "TMPDIR": str(runtime),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONPYCACHEPREFIX": str(runtime / "pycache"),
                "PYTHONIOENCODING": "utf-8",
            }
        )
        return environment

    def archify_spy(self, case: Path, log_path: Path) -> Path:
        """Create a test-local Archify shim whose call log survives env filtering."""

        wrapper = case / "fake-archify-spy.py"
        wrapper.write_text(
            "import json\n"
            "import runpy\n"
            "import sys\n"
            f"with open({str(log_path)!r}, 'a', encoding='utf-8') as stream:\n"
            "    stream.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            f"runpy.run_path({str(FAKE_ARCHIFY)!r}, run_name='__main__')\n",
            encoding="utf-8",
        )
        return wrapper

    @staticmethod
    def write_json(path: Path, value: object) -> None:
        path.write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def installed_copy(self, label: str) -> tuple[Path, Path, Path]:
        install_root = self.root / f"installed-{label}"
        installed_wizard = install_root / "wuyong-task-wizard"
        shutil.copytree(WIZARD_ROOT, installed_wizard)
        return install_root, installed_wizard, installed_wizard / "scripts" / BRIDGE.name

    def set_installed_activation_path(
        self,
        installed_wizard: Path,
        field: str,
        value: str,
    ) -> None:
        registry_path = installed_wizard / "internal-modules" / "registry.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        diagram_record = next(
            item
            for item in registry["modules"]
            if item.get("module_id") == "wuyong-diagram-designer"
        )
        diagram_record["activation"][field] = value
        self.write_json(registry_path, registry)

        capability_path = (
            installed_wizard
            / "internal-modules"
            / "wuyong-diagram-designer"
            / "module.capability.json"
        )
        capability = json.loads(capability_path.read_text(encoding="utf-8"))
        capability["facade"][field] = value
        self.write_json(capability_path, capability)

    def install_fake_facade(
        self,
        install_root: Path,
        installed_wizard: Path,
        *,
        marker_path: Path,
        mode: str,
        secret: str,
    ) -> Path:
        script_path = (
            installed_wizard
            / "internal-modules"
            / "wuyong-diagram-designer"
            / "scripts"
            / "public_test_fake_facade.py"
        )
        script_path.write_text(
            "import argparse\n"
            "import json\n"
            "import sys\n"
            "from pathlib import Path\n"
            "parser = argparse.ArgumentParser()\n"
            "parser.add_argument('--request', required=True)\n"
            "parser.add_argument('--result')\n"
            "args, _ = parser.parse_known_args()\n"
            f"Path({str(marker_path)!r}).write_text('started\\n', encoding='utf-8')\n"
            "request = json.loads(Path(args.request).read_text(encoding='utf-8'))\n"
            f"mode = {mode!r}\n"
            f"secret = {secret!r}\n"
            "if mode == 'malformed-json':\n"
            "    print('not-json:' + secret)\n"
            "elif mode == 'invalid-utf8-json-string':\n"
            "    encoded = json.dumps({'schema_version': 'wuyong-diagram-result/v1', "
            "'request_id': request['request_id'], 'untrusted': secret + ':sentinel'}).encode('utf-8')\n"
            "    sys.stdout.buffer.write(encoded.replace(b':sentinel', b':\\xff'))\n"
            "elif mode == 'request-id-mismatch':\n"
            "    print(json.dumps({'schema_version': 'wuyong-diagram-result/v1', "
            "'request_id': 'different-request-id', 'untrusted': secret}))\n"
            "elif mode == 'schema-invalid':\n"
            "    print(json.dumps({'schema_version': 'wuyong-diagram-result/v1', "
            "'request_id': request['request_id'], 'untrusted': secret}))\n"
            "elif mode in {'nonfinite-stdout', 'nonfinite-result-file'}:\n"
            "    from diagram_capability import _invalid_result\n"
            "    result = _invalid_result(request, [])\n"
            "    encoded = json.dumps(result, ensure_ascii=False)\n"
            "    if mode == 'nonfinite-stdout':\n"
            "        print(encoded[:-1] + ', \\\"nonfinite\\\": NaN}')\n"
            "    else:\n"
            "        Path(args.result).write_text(encoded[:-1] + ', \\\"nonfinite\\\": Infinity}\\n', "
            "encoding='utf-8')\n"
            "        print(encoded)\n"
            "else:\n"
            "    raise SystemExit('unsupported test mode')\n",
            encoding="utf-8",
        )
        entrypoint = script_path.relative_to(install_root).as_posix()
        self.set_installed_activation_path(installed_wizard, "entrypoint", entrypoint)
        return script_path

    def assert_pre_facade_failure_has_zero_side_effects(
        self,
        *,
        bridge: Path,
        case: Path,
        request_path: Path,
        cwd: Path,
        expected_status: str,
        expected_error_code: str,
        expected_activated: bool,
        facade_marker: Path,
    ) -> dict[str, object]:
        result_path = case / "results" / "must-not-exist-result.json"
        temp_root = case / "must-not-exist-engine-temp"
        archify_log = case / "must-not-exist-archify-log.jsonl"
        archify_bin = self.archify_spy(case, archify_log)
        completed, payload = self.run_bridge(
            bridge,
            user_text="Create an architecture diagram.",
            request_path=request_path,
            result_path=result_path,
            temp_root=temp_root,
            cwd=cwd,
            log_path=archify_log,
            archify_bin=archify_bin,
        )
        self.assertNotEqual(0, completed.returncode)
        self.assertEqual(expected_status, payload.get("status"))
        self.assertEqual(expected_error_code, payload.get("error_code"))
        self.assertIs(payload.get("activated"), expected_activated)
        if expected_activated:
            self.assertIsInstance(payload.get("module"), dict)
        else:
            self.assertIsNone(payload.get("module"))
        self.assertIsNone(payload.get("facade"))
        self.assertIsNone(payload.get("diagram_result"))
        self.assertIsNone(payload.get("result_identity"))
        self.assertFalse(facade_marker.exists(), "Facade process unexpectedly started")
        self.assertFalse(archify_log.exists(), "Archify unexpectedly started")
        self.assertFalse(temp_root.exists(), "Facade temp root unexpectedly created")
        self.assertFalse(result_path.exists(), "DiagramResult unexpectedly created")
        return payload

    def request(self, case: Path, diagram_type: str) -> tuple[Path, Path]:
        inputs = case / "inputs"
        results = case / "results"
        cwd = case / "repo"
        inputs.mkdir(parents=True)
        results.mkdir()
        cwd.mkdir()
        source = inputs / f"{diagram_type}.json"
        source.write_text('{"schema_version":1}\n', encoding="utf-8")
        request_path = inputs / "diagram-request.json"
        request = {
            "schema_version": "wuyong-diagram-request/v1",
            "request_id": f"public-{diagram_type}",
            "operation": "validate",
            "diagram_type": diagram_type,
            "source": {"format": "archify_typed_ir", "path": str(source)},
            "baseline": None,
            "patch": None,
            "output": {"quality": "standard", "visual_check": "skip"},
            "repository": None,
            "backend_policy": {
                "mode": "archify_required",
                "legacy_fallback": "deny",
                "semantic_loss": "reject",
            },
        }
        request_path.write_text(
            json.dumps(request, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return request_path, cwd

    def run_bridge(
        self,
        bridge: Path,
        *,
        user_text: str = "",
        task_intent: str | None = None,
        request_path: Path | None = None,
        result_path: Path | None = None,
        temp_root: Path | None = None,
        cwd: Path | None = None,
        log_path: Path,
        archify_bin: Path = FAKE_ARCHIFY,
    ) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
        argv = [sys.executable, str(bridge), "--user-text", user_text]
        for flag, value in (
            ("--task-intent", task_intent),
            ("--diagram-request", str(request_path) if request_path else None),
            ("--diagram-result", str(result_path) if result_path else None),
            ("--temp-root", str(temp_root) if temp_root else None),
            ("--cwd", str(cwd) if cwd else None),
        ):
            if value:
                argv.extend((flag, value))
        argv.extend(
            (
                "--archify-bin",
                str(archify_bin),
                "--archify-version",
                "2.15.0",
                "--timeout-seconds",
                "4",
            )
        )
        completed = subprocess.run(
            argv,
            cwd=str(cwd or self.root),
            env=self.environment(log_path),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
            shell=False,
        )
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            self.fail(
                f"bridge stdout is not JSON: {exc}; stdout={completed.stdout!r}; "
                f"stderr={completed.stderr!r}"
            )
        self.assertIsInstance(payload, dict)
        return completed, payload

    def assert_diagram_result(self, payload: dict[str, object], diagram_type: str) -> None:
        self.assertEqual("wuyong-diagram-activation/v1", payload.get("schema_version"))
        self.assertEqual("SUCCESS", payload.get("status"))
        self.assertIsNone(payload.get("error_code"))
        self.assertIs(payload.get("activated"), True)
        route = payload.get("route")
        self.assertIsInstance(route, dict)
        self.assertTrue(str(route.get("secondary_route_id") or "").endswith(".diagram"))
        self.assertEqual(["wuyong-diagram-designer"], route.get("optional_modules"))
        module = payload.get("module")
        self.assertIsInstance(module, dict)
        self.assertEqual("python-cli", module.get("activation", {}).get("kind"))
        self.assertEqual(
            "route.optional_modules:wuyong-diagram-designer",
            module.get("load_reason"),
        )
        self.assertEqual(
            "MODULE.md",
            Path(str(module.get("entry_path") or "")).name,
        )
        self.assertEqual(
            "wuyong-diagram-designer",
            Path(str(module.get("entry_path") or "")).parent.name,
        )
        facade = payload.get("facade")
        self.assertIsInstance(facade, dict)
        self.assertEqual("completed", facade.get("termination_reason"))
        self.assertIs(facade.get("timed_out"), False)
        self.assertIs(facade.get("stdout_truncated"), False)
        self.assertIs(facade.get("stderr_truncated"), False)
        self.assertGreater(facade.get("stdout_bytes", 0), 0)
        self.assertGreaterEqual(facade.get("stderr_bytes", -1), 0)
        result = payload.get("diagram_result")
        self.assertIsInstance(result, dict)
        errors = sorted(self.result_validator.iter_errors(result), key=lambda item: list(item.path))
        self.assertEqual([], [f"{list(item.path)}: {item.message}" for item in errors])
        self.assertEqual("SUCCESS", result.get("adapter_status"))
        self.assertEqual("archify", result.get("backend", {}).get("selected"))
        self.assertEqual("pass", result.get("engine_evidence", {}).get("status"))
        self.assertEqual("not_evaluated", result.get("task_verification", {}).get("status"))
        self.assertEqual(diagram_type, result.get("routing", {}).get("requested_type"))
        self.assertEqual(result.get("request_id"), payload.get("request_id"))
        identity = payload.get("result_identity")
        self.assertIsInstance(identity, dict)
        self.assertRegex(str(identity.get("id")), r"^sha256:[0-9a-f]{64}$")
        self.assertEqual(identity.get("sha256"), str(identity.get("id"))[7:])
        self.assertGreater(identity.get("bytes", 0), 0)

    def test_public_skill_progressively_points_to_the_installable_bridge(self) -> None:
        skill_text = (WIZARD_ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertEqual(1, skill_text.count("`scripts/diagram_activation_bridge.py`"))
        self.assertIn("references/diagram-activation.md", skill_text)
        self.assertTrue(BRIDGE.is_file())

        pointers = json.loads(CONTEXT_POINTERS.read_text(encoding="utf-8"))
        rows = [
            item
            for item in pointers["skills"]["wuyong-task-wizard"]
            if item.get("path") == "wuyong-task-wizard/references/diagram-activation.md"
        ]
        self.assertEqual(1, len(rows))
        self.assertIn("affirmative diagram intent", rows[0].get("load_when", ""))
        self.assertIn("negative-intent exclusion", rows[0].get("load_when", ""))

    def test_public_positive_intents_close_through_registered_facade(self) -> None:
        cases = (
            ("architecture-cn", "请绘制系统架构图。", None, "architecture"),
            ("workflow-cn", "请绘制订单审批工作流图。", None, "workflow"),
            ("sequence-en", "Draw a sequence diagram for the API calls.", None, "sequence"),
            ("explicit-diagram-task-intent", "", "diagram", "dataflow"),
        )
        for label, user_text, task_intent, diagram_type in cases:
            with self.subTest(case=label):
                case = self.root / label
                request_path, cwd = self.request(case, diagram_type)
                result_path = case / "results" / "diagram-result.json"
                temp_root = case / "engine-temp"
                log_path = case / "archify-calls.jsonl"
                archify_bin = self.archify_spy(case, log_path)
                completed, payload = self.run_bridge(
                    BRIDGE,
                    user_text=user_text,
                    task_intent=task_intent,
                    request_path=request_path,
                    result_path=result_path,
                    temp_root=temp_root,
                    cwd=cwd,
                    log_path=log_path,
                    archify_bin=archify_bin,
                )
                self.assertEqual(0, completed.returncode, completed.stderr)
                self.assert_diagram_result(payload, diagram_type)
                self.assertTrue(result_path.is_file())
                calls = [json.loads(line)[0] for line in log_path.read_text(encoding="utf-8").splitlines()]
                self.assertIn("validate", calls)

    def test_four_negative_intents_have_zero_facade_engine_and_temp_side_effects(self) -> None:
        cases = (
            ("ordinary-bugfix", "Fix the API pagination bug and add tests.", None),
            ("ordinary-code-analysis", "Analyze the authentication code impact.", None),
            ("diagram-negated", "Do not draw a sequence diagram; text only.", None),
            ("text-only-cn", "只要文字说明，不要画图。", None),
        )
        for label, user_text, task_intent in cases:
            with self.subTest(case=label):
                case = self.root / label
                case.mkdir()
                log_path = case / "archify-calls.jsonl"
                temp_root = case / "must-not-exist-temp"
                result_path = case / "must-not-exist-result.json"
                completed, payload = self.run_bridge(
                    BRIDGE,
                    user_text=user_text,
                    task_intent=task_intent,
                    result_path=result_path,
                    temp_root=temp_root,
                    cwd=case,
                    log_path=log_path,
                )
                self.assertEqual(0, completed.returncode, completed.stderr)
                self.assertEqual("NOT_ACTIVATED", payload.get("status"))
                self.assertIs(payload.get("activated"), False)
                self.assertIsNone(payload.get("module"))
                self.assertIsNone(payload.get("facade"))
                self.assertIsNone(payload.get("diagram_result"))
                self.assertFalse(log_path.exists())
                self.assertFalse(temp_root.exists())
                self.assertFalse(result_path.exists())

    def test_negative_in_process_spy_never_loads_loader_or_starts_facade(self) -> None:
        counters = {"route": 0, "loader": 0, "bounded_runner": 0}
        temp_root = self.root / "spy-must-not-exist-temp"
        artifact = self.root / "spy-must-not-exist-artifact.html"

        class RouteEngineSpy:
            INDEPENDENT_REVIEW_POLICY_PATH: Path | None = None

            @staticmethod
            def decide_route(**_: object) -> dict[str, object]:
                counters["route"] += 1
                return {
                    "status": "ok",
                    "primary_route_id": "bugfix",
                    "secondary_route_id": None,
                    "optional_modules": [],
                    "execution_mode": "direct-execution",
                }

        def load_spy(path: Path, _: str) -> object:
            if path == BRIDGE_MODULE.ROUTE_ENGINE_PATH:
                return RouteEngineSpy()
            if path == BRIDGE_MODULE.LOADER_PATH:
                counters["loader"] += 1
                raise AssertionError("negative route loaded the internal module loader")
            if path == BRIDGE_MODULE.BOUNDED_RUNNER_PATH:
                counters["bounded_runner"] += 1
                raise AssertionError("negative route loaded the bounded process runner")
            raise AssertionError(f"negative route loaded unexpected module: {path}")

        with mock.patch.object(BRIDGE_MODULE, "_load_module", side_effect=load_spy):
            payload = BRIDGE_MODULE.activate_diagram(
                user_text="Fix the API pagination bug and add tests.",
                temp_root=str(temp_root),
            )

        self.assertEqual("NOT_ACTIVATED", payload.get("status"))
        self.assertEqual({"route": 1, "loader": 0, "bounded_runner": 0}, counters)
        self.assertFalse(temp_root.exists())
        self.assertFalse(artifact.exists())

    def test_positive_intent_without_diagram_request_fails_before_facade(self) -> None:
        case = self.root / "missing-request"
        case.mkdir()
        log_path = case / "archify-calls.jsonl"
        temp_root = case / "must-not-exist-temp"
        archify_bin = self.archify_spy(case, log_path)
        completed, payload = self.run_bridge(
            BRIDGE,
            user_text="Create an architecture diagram.",
            temp_root=temp_root,
            cwd=case,
            log_path=log_path,
            archify_bin=archify_bin,
        )
        self.assertNotEqual(0, completed.returncode)
        self.assertEqual("INVALID_REQUEST", payload.get("status"))
        self.assertIs(payload.get("activated"), True)
        module = payload.get("module")
        self.assertIsInstance(module, dict)
        self.assertEqual(
            "route.optional_modules:wuyong-diagram-designer",
            module.get("load_reason"),
        )
        self.assertEqual("MODULE.md", Path(str(module.get("entry_path") or "")).name)
        self.assertIsNone(payload.get("facade"))
        self.assertFalse(log_path.exists())
        self.assertFalse(temp_root.exists())

    def test_request_schema_failures_are_zero_process_side_effects(self) -> None:
        def remove_required(value: dict[str, object]) -> None:
            value.pop("request_id")

        def use_wrong_type(value: dict[str, object]) -> None:
            value["request_id"] = 42

        def use_unsupported_version(value: dict[str, object]) -> None:
            value["schema_version"] = "wuyong-diagram-request/v999"

        cases = (
            ("missing-required", remove_required),
            ("wrong-field-type", use_wrong_type),
            ("unsupported-schema-version", use_unsupported_version),
        )
        for label, mutate in cases:
            with self.subTest(case=label):
                install_root, installed_wizard, installed_bridge = self.installed_copy(label)
                case = self.root / f"request-schema-{label}"
                request_path, cwd = self.request(case, "architecture")
                facade_marker = case / "must-not-exist-facade-marker.txt"
                self.install_fake_facade(
                    install_root,
                    installed_wizard,
                    marker_path=facade_marker,
                    mode="schema-invalid",
                    secret="must-not-run",
                )
                request = json.loads(request_path.read_text(encoding="utf-8"))
                mutate(request)
                self.write_json(request_path, request)

                payload = self.assert_pre_facade_failure_has_zero_side_effects(
                    bridge=installed_bridge,
                    case=case,
                    request_path=request_path,
                    cwd=cwd,
                    expected_status="INVALID_REQUEST",
                    expected_error_code="INVALID_DIAGRAM_REQUEST",
                    expected_activated=True,
                    facade_marker=facade_marker,
                )
                self.assertIsNone(payload.get("request_id"))

    def test_nonfinite_request_constants_fail_before_facade(self) -> None:
        for label, constant in (
            ("nan", "NaN"),
            ("infinity", "Infinity"),
            ("negative-infinity", "-Infinity"),
        ):
            with self.subTest(constant=constant):
                install_root, installed_wizard, installed_bridge = self.installed_copy(
                    f"nonfinite-request-{label}"
                )
                case = self.root / f"nonfinite-request-{label}"
                request_path, cwd = self.request(case, "architecture")
                facade_marker = case / "must-not-exist-facade-marker.txt"
                self.install_fake_facade(
                    install_root,
                    installed_wizard,
                    marker_path=facade_marker,
                    mode="schema-invalid",
                    secret="must-not-run",
                )
                original = request_path.read_text(encoding="utf-8")
                modified = original.replace(
                    '"request_id": "public-architecture"',
                    f'"request_id": {constant}',
                    1,
                )
                self.assertNotEqual(original, modified)
                request_path.write_text(modified, encoding="utf-8")

                payload = self.assert_pre_facade_failure_has_zero_side_effects(
                    bridge=installed_bridge,
                    case=case,
                    request_path=request_path,
                    cwd=cwd,
                    expected_status="INVALID_REQUEST",
                    expected_error_code="INVALID_DIAGRAM_REQUEST",
                    expected_activated=True,
                    facade_marker=facade_marker,
                )
                self.assertIn("non-finite numeric constant", " ".join(payload.get("errors") or []))

    def test_nonfinite_schema_constants_fail_before_facade(self) -> None:
        for label, constant in (
            ("nan", "NaN"),
            ("infinity", "Infinity"),
            ("negative-infinity", "-Infinity"),
        ):
            with self.subTest(constant=constant):
                install_root, installed_wizard, installed_bridge = self.installed_copy(
                    f"nonfinite-schema-{label}"
                )
                case = self.root / f"nonfinite-schema-{label}"
                request_path, cwd = self.request(case, "architecture")
                facade_marker = case / "must-not-exist-facade-marker.txt"
                self.install_fake_facade(
                    install_root,
                    installed_wizard,
                    marker_path=facade_marker,
                    mode="schema-invalid",
                    secret="must-not-run",
                )
                input_schema = (
                    installed_wizard
                    / "internal-modules"
                    / "wuyong-diagram-designer"
                    / "templates"
                    / "diagram-request.schema.json"
                )
                input_schema.write_text(
                    f'{{"type":"object","nonfinite":{constant}}}\n',
                    encoding="utf-8",
                )

                payload = self.assert_pre_facade_failure_has_zero_side_effects(
                    bridge=installed_bridge,
                    case=case,
                    request_path=request_path,
                    cwd=cwd,
                    expected_status="INVALID_REQUEST",
                    expected_error_code="SCHEMA_INVALID",
                    expected_activated=True,
                    facade_marker=facade_marker,
                )
                self.assertIn("non-finite numeric constant", " ".join(payload.get("errors") or []))

    def test_nonfinite_module_capability_json_is_rejected(self) -> None:
        capability_path = self.root / "module.capability.json"
        for label, constant in (
            ("nan", "NaN"),
            ("infinity", "Infinity"),
            ("negative-infinity", "-Infinity"),
        ):
            with self.subTest(constant=constant):
                capability_path.write_text(
                    '{"facade":{"entrypoint":'
                    + constant
                    + ',"input_schema":"input.json","output_schema":"output.json"}}\n',
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(ValueError, "non-finite numeric constant"):
                    BRIDGE_MODULE._read_capability_facade(capability_path)

    def test_registry_schema_path_failures_are_zero_process_side_effects(self) -> None:
        outside_schema = self.root / "outside-registry-schema.json"
        self.write_json(outside_schema, {"type": "object"})
        cases = (
            ("absolute-input", "input_schema", str(outside_schema.resolve()), "SCHEMA_PATH_OUT_OF_SCOPE"),
            ("parent-output", "output_schema", "../outside-registry-schema.json", "SCHEMA_PATH_OUT_OF_SCOPE"),
            (
                "missing-input",
                "input_schema",
                (
                    "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/"
                    "templates/missing-diagram-request.schema.json"
                ),
                "SCHEMA_NOT_FOUND",
            ),
        )
        for label, field, schema_path, expected_error_code in cases:
            with self.subTest(case=label):
                install_root, installed_wizard, installed_bridge = self.installed_copy(
                    f"schema-path-{label}"
                )
                case = self.root / f"schema-path-{label}"
                request_path, cwd = self.request(case, "architecture")
                facade_marker = case / "must-not-exist-facade-marker.txt"
                self.install_fake_facade(
                    install_root,
                    installed_wizard,
                    marker_path=facade_marker,
                    mode="schema-invalid",
                    secret="must-not-run",
                )
                self.set_installed_activation_path(installed_wizard, field, schema_path)

                self.assert_pre_facade_failure_has_zero_side_effects(
                    bridge=installed_bridge,
                    case=case,
                    request_path=request_path,
                    cwd=cwd,
                    expected_status="MODULE_RESOLUTION_FAILED",
                    expected_error_code=expected_error_code,
                    expected_activated=False,
                    facade_marker=facade_marker,
                )

    def test_schema_contract_safety_failures_are_zero_process_side_effects(self) -> None:
        cases = (
            ("remote-ref", "SCHEMA_REFERENCE_NOT_ALLOWED"),
            ("oversized", "SCHEMA_TOO_LARGE"),
        )
        for label, expected_error_code in cases:
            with self.subTest(case=label):
                install_root, installed_wizard, installed_bridge = self.installed_copy(
                    f"schema-contract-{label}"
                )
                case = self.root / f"schema-contract-{label}"
                request_path, cwd = self.request(case, "architecture")
                facade_marker = case / "must-not-exist-facade-marker.txt"
                self.install_fake_facade(
                    install_root,
                    installed_wizard,
                    marker_path=facade_marker,
                    mode="schema-invalid",
                    secret="must-not-run",
                )
                input_schema = (
                    installed_wizard
                    / "internal-modules"
                    / "wuyong-diagram-designer"
                    / "templates"
                    / "diagram-request.schema.json"
                )
                if label == "remote-ref":
                    self.write_json(
                        input_schema,
                        {
                            "$schema": "https://json-schema.org/draft/2020-12/schema",
                            "$ref": "https://untrusted.invalid/diagram-request.schema.json",
                        },
                    )
                else:
                    input_schema.write_text(
                        '{"type":"object","description":"'
                        + ("x" * (1024 * 1024 + 128))
                        + '"}\n',
                        encoding="utf-8",
                    )

                self.assert_pre_facade_failure_has_zero_side_effects(
                    bridge=installed_bridge,
                    case=case,
                    request_path=request_path,
                    cwd=cwd,
                    expected_status="INVALID_REQUEST",
                    expected_error_code=expected_error_code,
                    expected_activated=True,
                    facade_marker=facade_marker,
                )

    def test_untrusted_facade_results_fail_closed_without_payload_echo(self) -> None:
        cases = (
            ("malformed-json", "facade-malformed-json-secret"),
            ("invalid-utf8-json-string", "facade-invalid-utf8-secret"),
            ("request-id-mismatch", "facade-request-id-secret"),
            ("schema-invalid", "facade-invalid-result-secret"),
        )
        for mode, secret in cases:
            with self.subTest(case=mode):
                install_root, installed_wizard, installed_bridge = self.installed_copy(
                    f"facade-result-{mode}"
                )
                case = self.root / f"facade-result-{mode}"
                request_path, cwd = self.request(case, "architecture")
                result_path = case / "results" / "must-not-exist-result.json"
                temp_root = case / "facade-temp"
                archify_log = case / "must-not-exist-archify-log.jsonl"
                facade_marker = case / "facade-started.txt"
                self.install_fake_facade(
                    install_root,
                    installed_wizard,
                    marker_path=facade_marker,
                    mode=mode,
                    secret=secret,
                )
                archify_bin = self.archify_spy(case, archify_log)

                completed, payload = self.run_bridge(
                    installed_bridge,
                    user_text="Create an architecture diagram.",
                    request_path=request_path,
                    result_path=result_path,
                    temp_root=temp_root,
                    cwd=cwd,
                    log_path=archify_log,
                    archify_bin=archify_bin,
                )
                self.assertNotEqual(0, completed.returncode)
                self.assertEqual("INVOCATION_FAILED", payload.get("status"))
                self.assertEqual("INVALID_DIAGRAM_RESULT", payload.get("error_code"))
                self.assertIs(payload.get("activated"), True)
                self.assertEqual("public-architecture", payload.get("request_id"))
                self.assertIsNone(payload.get("diagram_result"))
                self.assertIsNone(payload.get("result_identity"))
                self.assertTrue(facade_marker.is_file())
                self.assertFalse(archify_log.exists())
                self.assertFalse(result_path.exists())
                facade = payload.get("facade")
                self.assertIsInstance(facade, dict)
                self.assertEqual("completed", facade.get("termination_reason"))
                self.assertIs(facade.get("timed_out"), False)
                self.assertGreater(facade.get("stdout_bytes", 0), 0)
                self.assertGreaterEqual(facade.get("stderr_bytes", -1), 0)
                self.assertNotIn(secret, completed.stdout)
                self.assertNotIn(secret, completed.stderr)
                self.assertNotIn(secret, json.dumps(payload, ensure_ascii=False))
                self.assertLessEqual(max(map(len, payload.get("errors") or [""])), 512)

    def test_nonfinite_facade_stdout_and_result_file_fail_closed(self) -> None:
        for mode, result_file_expected in (
            ("nonfinite-stdout", False),
            ("nonfinite-result-file", True),
        ):
            with self.subTest(mode=mode):
                install_root, installed_wizard, installed_bridge = self.installed_copy(mode)
                case = self.root / mode
                request_path, cwd = self.request(case, "architecture")
                result_path = case / "results" / "diagram-result.json"
                temp_root = case / "facade-temp"
                archify_log = case / "must-not-exist-archify-log.jsonl"
                facade_marker = case / "facade-started.txt"
                self.install_fake_facade(
                    install_root,
                    installed_wizard,
                    marker_path=facade_marker,
                    mode=mode,
                    secret="nonfinite-result-secret",
                )
                completed, payload = self.run_bridge(
                    installed_bridge,
                    user_text="Create an architecture diagram.",
                    request_path=request_path,
                    result_path=result_path,
                    temp_root=temp_root,
                    cwd=cwd,
                    log_path=archify_log,
                    archify_bin=self.archify_spy(case, archify_log),
                )

                self.assertNotEqual(0, completed.returncode)
                self.assertEqual("INVOCATION_FAILED", payload.get("status"))
                self.assertEqual("INVALID_DIAGRAM_RESULT", payload.get("error_code"))
                self.assertIn("non-finite numeric constant", " ".join(payload.get("errors") or []))
                self.assertTrue(facade_marker.is_file())
                self.assertFalse(archify_log.exists())
                self.assertEqual(result_file_expected, result_path.exists())

    def test_installed_copy_uses_only_skill_local_route_loader_and_facade(self) -> None:
        install_root = self.root / "installed-skills"
        installed_wizard = install_root / "wuyong-task-wizard"
        shutil.copytree(WIZARD_ROOT, installed_wizard)
        installed_bridge = installed_wizard / "scripts" / "diagram_activation_bridge.py"
        case = self.root / "installed-copy-case"
        request_path, cwd = self.request(case, "workflow")
        result_path = case / "results" / "diagram-result.json"
        temp_root = case / "engine-temp"
        log_path = case / "archify-calls.jsonl"
        archify_bin = self.archify_spy(case, log_path)
        completed, payload = self.run_bridge(
            installed_bridge,
            user_text="Create a workflow diagram.",
            request_path=request_path,
            result_path=result_path,
            temp_root=temp_root,
            cwd=cwd,
            log_path=log_path,
            archify_bin=archify_bin,
        )
        self.assertEqual(0, completed.returncode, completed.stderr + completed.stdout)
        self.assert_diagram_result(payload, "workflow")
        entrypoint = payload.get("facade", {}).get("entrypoint")
        self.assertTrue(
            str((install_root / str(entrypoint)).resolve()).startswith(str(installed_wizard.resolve()))
        )

    def test_installed_registry_paths_fail_before_module_or_facade_reads(self) -> None:
        cases = (
            ("absolute-entry", "entry", str((self.root / "outside-module.md").resolve())),
            ("parent-entry", "entry", "../outside-module.md"),
            ("foreign-capability", "capability", "wuyong-task-wizard/SKILL.md"),
        )
        (self.root / "outside-module.md").write_text("must not be a module\n", encoding="utf-8")
        for label, field, value in cases:
            with self.subTest(case=label):
                install_root = self.root / f"installed-{label}"
                installed_wizard = install_root / "wuyong-task-wizard"
                shutil.copytree(WIZARD_ROOT, installed_wizard)
                registry_path = installed_wizard / "internal-modules" / "registry.json"
                registry = json.loads(registry_path.read_text(encoding="utf-8"))
                diagram_record = next(
                    item
                    for item in registry["modules"]
                    if item.get("module_id") == "wuyong-diagram-designer"
                )
                diagram_record[field] = value
                registry_path.write_text(
                    json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                case = self.root / f"malformed-{label}"
                case.mkdir()
                log_path = case / "archify-calls.jsonl"
                temp_root = case / "must-not-exist-temp"
                completed, payload = self.run_bridge(
                    installed_wizard / "scripts" / "diagram_activation_bridge.py",
                    user_text="Create an architecture diagram.",
                    temp_root=temp_root,
                    cwd=case,
                    log_path=log_path,
                )
                self.assertNotEqual(0, completed.returncode)
                self.assertEqual("MODULE_RESOLUTION_FAILED", payload.get("status"))
                self.assertIs(payload.get("activated"), False)
                self.assertIsNone(payload.get("module"))
                self.assertIsNone(payload.get("facade"))
                self.assertFalse(log_path.exists())
                self.assertFalse(temp_root.exists())


if __name__ == "__main__":
    unittest.main()
