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
        result = payload.get("diagram_result")
        self.assertIsInstance(result, dict)
        errors = sorted(self.result_validator.iter_errors(result), key=lambda item: list(item.path))
        self.assertEqual([], [f"{list(item.path)}: {item.message}" for item in errors])
        self.assertEqual("SUCCESS", result.get("adapter_status"))
        self.assertEqual("archify", result.get("backend", {}).get("selected"))
        self.assertEqual("pass", result.get("engine_evidence", {}).get("status"))
        self.assertEqual("not_evaluated", result.get("task_verification", {}).get("status"))
        self.assertEqual(diagram_type, result.get("routing", {}).get("requested_type"))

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
        counters = {"route": 0, "loader": 0, "subprocess": 0}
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
            counters["loader"] += 1
            raise AssertionError("negative route loaded the internal module loader")

        def subprocess_spy(*_: object, **__: object) -> object:
            counters["subprocess"] += 1
            raise AssertionError("negative route launched the facade/Archify subprocess")

        with mock.patch.object(BRIDGE_MODULE, "_load_module", side_effect=load_spy), mock.patch.object(
            BRIDGE_MODULE.subprocess,
            "run",
            side_effect=subprocess_spy,
        ):
            payload = BRIDGE_MODULE.activate_diagram(
                user_text="Fix the API pagination bug and add tests.",
                temp_root=str(temp_root),
            )

        self.assertEqual("NOT_ACTIVATED", payload.get("status"))
        self.assertEqual({"route": 1, "loader": 0, "subprocess": 0}, counters)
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
