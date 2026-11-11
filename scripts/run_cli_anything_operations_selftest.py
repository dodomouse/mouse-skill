"""Behavioral tests for the self-contained pinned CLI-Anything integration."""
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[1]
PACKAGE = REPO / "wuyong-task-wizard/internal-runtime/cli-anything-integration"
ARTIFACT = Path(os.environ.get("WUYONG_CLI_ANYTHING_TEST_ARTIFACT_ROOT",
    REPO / "codex_artifact/less-ai-capabilities-20261106/audit-image-inventory/cli-anything-tests")).resolve()
ARTIFACT.mkdir(parents=True, exist_ok=True)


def load(path, name):
    loader = SourceFileLoader(name, str(path))
    module = types.ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module
    exec(compile(loader.get_source(name), str(path), "exec"), module.__dict__)
    return module


operations = load(PACKAGE / "operations.py", "_cli_anything_test_operations")

BACKEND = '''"""Synthetic application's real text-export backend used for integration evidence."""
from pathlib import Path
def transform(source, destination):
    text = Path(source).read_text(encoding="utf-8").upper()
    Path(destination).write_text(text, encoding="utf-8")
    return {"content": text, "characters": len(text)}
def add(left, right):
    return left + right
'''
EXPORT = {"name": "transform", "function": "transform", "description": "Export real UTF-8 text as uppercase.",
          "arguments": [{"name": "source", "type": "str"}, {"name": "destination", "type": "str"}],
          "sample": {"arguments": {"source": "{work}/input.txt", "destination": "{work}/output.txt"},
                     "files": {"input.txt": "mouse café 😀\n"}, "output_files": {"output.txt": "MOUSE CAFÉ 😀\n"},
                     "expected": {"content": "MOUSE CAFÉ 😀\n", "characters": 13}}}
ADD = {"name": "add", "function": "add", "arguments": [{"name": "left", "type": "int"}, {"name": "right", "type": "int"}],
       "sample": {"arguments": {"left": 7, "right": 8}, "expected": 15}}


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ARTIFACT)
        self.workspace = Path(self.temp.name)
        (self.workspace / "engine.py").write_text(BACKEND, encoding="utf-8")
        self.spec = {"name": "synthetic_app", "backend": "engine.py", "actions": [json.loads(json.dumps(EXPORT))]}

    def tearDown(self):
        self.temp.cleanup()

    def build(self, module=operations):
        result = module.build(self.workspace, "synthetic_app", self.spec)
        return Path(result["development_harness"])

    def test_pin_complete_license_and_no_backend_execution_during_build(self):
        verified = operations.verify_resources()
        self.assertEqual(verified["files"], 21)
        self.assertEqual(verified["upstream"]["license"], "Apache-2.0")
        backend = self.workspace / "engine.py"
        backend.write_text("raise RuntimeError('build must never import backend')\n" + BACKEND.replace('"""Synthetic application\'s real text-export backend used for integration evidence."""', ''), encoding="utf-8")
        harness = self.build()
        self.assertTrue((harness / "skills/cli-anything-synthetic-app/SKILL.md").is_file())
        self.assertFalse((harness / "cli_anything/__init__.py").exists())
        self.assertFalse(list(self.workspace.rglob("__pycache__")))

    def test_pinned_generator_extracts_nested_decorators_and_typed_async_commands(self):
        operations.verify_resources()
        generator = operations._module("_cli_ast_regression", PACKAGE / "vendor/scripts/skill_generator.py.source")
        source = self.workspace / "typed_cli.py"
        source.write_text(
            'raise RuntimeError("source inspection must not execute target code")\n'
            '@click.group(context_settings=dict(help_option_names=["-h", "--help"]))\n'
            'def cli(json_output: bool) -> None:\n    pass\n'
            '@cli.group(name="remote-access")\n'
            'def remotes() -> None:\n    pass\n'
            '@remotes.command(name="list-active", context_settings=dict(ignore_unknown_options=True))\n'
            '@click.option("--choice", type=click.Choice(["a", "b"]))\n'
            'async def list_active(choice: str) -> None:\n    """List active records."""\n    pass\n',
            encoding="utf-8",
        )
        groups = {group.name: group for group in generator.extract_commands_from_cli(source)}
        self.assertEqual(list(groups), ["Cli", "Remote Access"])
        self.assertEqual([command.name for command in groups["Remote Access"].commands], ["list-active"])
        self.assertEqual(groups["Remote Access"].commands[0].description, "List active records.")

    def test_real_backend_help_export_generated_tests_and_truthful_boundaries(self):
        harness = self.build()
        result = operations.test(self.workspace, harness)
        self.assertEqual(result["development_tests"], "pass", result)
        self.assertEqual(result["tests_run"], 4)
        self.assertEqual(result["skipped_count"], 0)
        self.assertIn("Verified real backend artifact:", result["output"])
        self.assertIn("development module", result["output"])
        self.assertEqual(result["production_security_audit"], "unverified")
        self.assertEqual(result["installed_release"], "unverified")
        self.assertFalse(result["production_ready"])
        self.assertIn("Development test results", (harness / "cli_anything/synthetic_app/tests/TEST.md").read_text(encoding="utf-8"))
        self.assertFalse(list(self.workspace.rglob("__pycache__")))

    def test_additive_refine_preserves_code_and_enables_real_operation(self):
        harness = self.build()
        cli = harness / "cli_anything/synthetic_app/synthetic_app_cli.py"
        old = cli.read_bytes()
        refined = operations.refine(self.workspace, harness, [ADD])
        self.assertEqual(refined["added"], ["add"])
        self.assertEqual(cli.read_bytes(), old)
        result = operations.test(self.workspace, harness)
        self.assertEqual(result["development_tests"], "pass", result)
        with self.assertRaisesRegex(operations.OperationError, "additive"):
            operations.refine(self.workspace, harness, [ADD])
        listed = operations.list_harnesses(self.workspace, depth=1)
        self.assertEqual([item["name"] for item in listed["generated"]], ["synthetic_app"])

    def test_missing_or_changed_backend_and_failed_test_never_pass_or_write_results(self):
        harness = self.build()
        package = harness / "cli_anything/synthetic_app"
        plan = package / "tests/TEST.md"
        original = plan.read_bytes()
        config = json.loads((package / "operations.json").read_text())
        config["actions"][0]["sample"]["expected"] = {"wrong": True}
        (package / "operations.json").write_text(json.dumps(config), encoding="utf-8")
        result = operations.test(self.workspace, harness)
        self.assertEqual(result["development_tests"], "blocked")
        self.assertNotEqual(result["returncode"], 0)
        self.assertEqual(plan.read_bytes(), original)
        (self.workspace / "engine.py").write_text(BACKEND + "\n# changed\n", encoding="utf-8")
        self.assertEqual(operations.validate(self.workspace, harness)["structural_status"], "blocked")
        (self.workspace / "engine.py").unlink()
        with self.assertRaises(OSError):
            operations.validate(self.workspace, harness)

    def test_resource_tampering_fails_before_generation_and_copied_runtime_is_independent(self):
        copied = self.workspace / "copied-runtime"
        shutil.copytree(PACKAGE, copied)
        module = load(copied / "operations.py", "_copied_cli_anything")
        self.assertEqual(module.verify_resources()["status"], "pass")
        harness = self.build(module)
        self.assertEqual(module.test(self.workspace, harness)["development_tests"], "pass")
        source = copied / "vendor/scripts/repl_skin.py.source"
        source.write_text(source.read_text(encoding="utf-8") + "\n# tampered\n", encoding="utf-8")
        with self.assertRaisesRegex(module.OperationError, "digest"):
            module.build(self.workspace, "other", self.spec)
        self.assertFalse((self.workspace / "other").exists())

    def test_invalid_paths_budget_signatures_and_no_overwrite(self):
        with self.assertRaises(operations.OperationError):
            operations.build(self.workspace, "../escape", self.spec)
        for name in ("../evil", "Bad", "private-name"):
            with self.subTest(name=name), self.assertRaises(operations.OperationError):
                operations.build(self.workspace, "invalid", {**self.spec, "name": name})
        wrong = json.loads(json.dumps(self.spec))
        wrong["actions"][0]["sample"]["files"] = {"../escape": "bad"}
        with self.assertRaises(operations.OperationError):
            operations.build(self.workspace, "invalid", wrong)
        wrong = json.loads(json.dumps(self.spec))
        wrong["actions"][0]["function"] = "missing"
        with self.assertRaises(operations.OperationError):
            operations.build(self.workspace, "invalid", wrong)
        with self.assertRaises(operations.OperationError):
            operations.build(self.workspace, "invalid", {**self.spec, "actions": [ADD] * 33})
        oversized = self.workspace / "oversized.py"
        oversized.write_bytes(b"#" * (operations.MAX_TEXT + 1))
        with self.assertRaisesRegex(operations.OperationError, "budget"):
            operations.build(self.workspace, "invalid", {**self.spec, "backend": "oversized.py"})
        self.build()
        with self.assertRaisesRegex(operations.OperationError, "already exist"):
            self.build()

    def test_real_runner_output_limit_and_timeout_are_reported(self):
        environment = os.environ.copy()
        excessive = operations._run([sys.executable, "-B", "-c", "import sys; sys.stdout.write('x'*400000); sys.stdout.flush()"],
                                   str(self.workspace), environment, 10)
        self.assertTrue(excessive["truncated"])
        self.assertLessEqual(len(excessive["output"].encode("utf-8")), operations.MAX_OUTPUT)
        timeout = operations._run([sys.executable, "-B", "-c", "import time; time.sleep(5)"],
                                 str(self.workspace), environment, 1)
        self.assertTrue(timeout["timed_out"])
        self.assertNotEqual(timeout["returncode"], 0)

    def test_symlink_rejected_without_modification(self):
        actual = self.workspace / "actual.py"
        actual.write_text(BACKEND, encoding="utf-8")
        link = self.workspace / "linked.py"
        try:
            link.symlink_to(actual)
        except OSError as exc:
            self.skipTest("Host does not permit creation of test symlinks: " + str(exc))
        before = actual.read_bytes()
        with self.assertRaisesRegex(operations.OperationError, "Links"):
            operations.build(self.workspace, "invalid", {**self.spec, "backend": "linked.py"})
        self.assertEqual(actual.read_bytes(), before)

    def test_cli_json_unicode_and_full_methodology_resource_entry(self):
        spec = self.workspace / "spec.json"
        spec.write_text(json.dumps(self.spec), encoding="utf-8")
        env = os.environ.copy()
        env.pop("PYTHONUTF8", None); env.pop("PYTHONIOENCODING", None)
        command = [sys.executable, "-X", "utf8=0", "-B", str(REPO / "scripts/cli_anything_operations.py"),
                   "--workspace", str(self.workspace), "build", "--spec", "spec.json", "--output", "产物😀"]
        completed = subprocess.run(command, capture_output=True, env=env, timeout=30)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout.decode("utf-8"))["status"], "partial")
        reading = operations.resources("build")
        self.assertEqual(len(reading["required_reading"]), 3)
        self.assertEqual(len(reading["guides"]), 8)
        self.assertTrue(all(Path(p).is_file() for p in reading["required_reading"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
