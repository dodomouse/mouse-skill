#!/usr/bin/env python3

"""Selftest for user-scope skill installation defaults."""



from __future__ import annotations



import json

import os

import shutil

import subprocess

import sys

import tempfile

from pathlib import Path

from wuyong_skill_sets import DISCOVERABLE_SKILLS





ROOT = Path(__file__).resolve().parent.parent

REGISTRY_PATH = ROOT / "wuyong-skill-versions.md"





def extract_json_document(text: str) -> str:

    fence = "```json"

    start = text.find(fence)

    if start == -1:

        raise ValueError(f"{REGISTRY_PATH.name} must contain a ```json fenced block")

    json_start = text.find("\n", start)

    if json_start == -1:

        raise ValueError(f"{REGISTRY_PATH.name} has an unterminated ```json fence")

    end = text.find("```", json_start + 1)

    if end == -1:

        raise ValueError(f"{REGISTRY_PATH.name} has an unterminated ```json fenced block")

    return text[json_start + 1 : end].strip()





def expected_skill_names() -> list[str]:
    registry = json.loads(extract_json_document(REGISTRY_PATH.read_text(encoding="utf-8")))
    names = sorted(item["name"] for item in registry["skills"])
    assert_true(names == sorted(DISCOVERABLE_SKILLS), f"registry must list exactly discoverable skills: {names}")
    return names


def installed_skill_names(root: Path) -> list[str]:

    if not root.exists():

        return []

    return sorted(path.name for path in root.glob("wuyong-*") if path.is_dir())





def run_install(
    tmpdir: Path,
    *args: str,
    explicit_user_root: bool = False,
    skip_external_dependencies: bool = True,
    env_overrides: dict[str, str] | None = None,
) -> None:

    env = os.environ.copy()

    env["HOME"] = str(tmpdir / "home")

    env["CODEX_HOME"] = str(tmpdir / "codex-home")

    if explicit_user_root:

        env["AISKILL_SKILLS_ROOT"] = str(tmpdir / "explicit-user-skills")

    else:

        env.pop("AISKILL_SKILLS_ROOT", None)

    env.update(env_overrides or {})

    Path(env["HOME"]).mkdir(parents=True, exist_ok=True)

    command = [
        "bash",
        str(ROOT / "install.sh"),
    ]
    if skip_external_dependencies:
        command.append("--skip-external-dependencies")
    command.extend(args)

    result = subprocess.run(

        command,

        cwd=ROOT,

        env=env,

        text=True,

        encoding="utf-8",

        errors="replace",

        capture_output=True,

        check=False,

    )

    if result.returncode != 0:

        raise AssertionError(f"install failed: {command}\nstdout={result.stdout}\nstderr={result.stderr}")


def write_bootstrap_recorder(tmpdir: Path) -> tuple[Path, dict[str, str]]:
    recorder_path = tmpdir / "bootstrap-recorder.py"
    record_path = tmpdir / "bootstrap-record.json"
    bin_dir = tmpdir / "recorder-bin"
    bin_dir.mkdir()
    python_wrapper = bin_dir / "python3"
    recorder_path.write_text(
        """\
import importlib.util
import json
import os
import sys
from pathlib import Path
from unittest import mock

target = Path(sys.argv[1]).resolve()
forwarded = sys.argv[2:]
spec = importlib.util.spec_from_file_location("bootstrap_install_scope_recorder", target)
if spec is None or spec.loader is None:
    raise SystemExit("cannot load external dependency bootstrap")
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

events = {
    "argv": forwarded,
    "detect": [],
    "leases": [],
    "execute_plans": [],
    "runtime_smokes": [],
    "codex_home": os.environ["CODEX_HOME"],
    "home": os.environ["HOME"],
}

class NoCommandRunner:
    def run(self, argv, **kwargs):
        raise AssertionError(f"unexpected bootstrap subprocess: {argv!r}")

def fake_context(args):
    return module.BootstrapContext(
        codex_home=Path(os.environ["CODEX_HOME"]),
        home=Path(os.environ["HOME"]),
        platform="windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux",
        scope=args.scope,
        runner=NoCommandRunner(),
        executables={
            "git": "git",
            "pipx": None,
            "python": sys.executable,
            "powershell": None,
            "bash": "bash",
        },
        command_paths={},
        distribution_versions={},
        distribution_entry_points={},
        environment={},
    )

def fake_detect(self, provider_id, *, offline=False):
    events["detect"].append(provider_id)
    result = self._base_result(provider_id)
    if provider_id == "cli-anything":
        result.update({"status": "present", "identity_status": "verified"})
    return result

def fake_acquire(self):
    events["leases"].append(self.provider_id)
    return self

def fake_release(self):
    return None

def fake_execute(self, provider_id, plan):
    events["execute_plans"].append(provider_id)
    return False, "recorder blocked provider execution"

def fake_runtime_smoke(self, detected):
    events["runtime_smokes"].append(detected.get("provider_id", "ralph-loop"))
    return False, "recorder blocked runtime smoke"

sys.argv = [str(target), *forwarded]
main_exit_code = 97
error = ""
try:
    with mock.patch.object(module, "build_context", fake_context), \
         mock.patch.object(module.ExternalDependencyManager, "detect", fake_detect), \
         mock.patch.object(module._ProviderInstallLease, "acquire", fake_acquire), \
         mock.patch.object(module._ProviderInstallLease, "release", fake_release), \
         mock.patch.object(module.ExternalDependencyManager, "_execute_plan", fake_execute), \
         mock.patch.object(module.ExternalDependencyManager, "_verify_existing_ralph_runtime", fake_runtime_smoke):
        main_exit_code = module.main()
except BaseException as exc:
    error = f"{type(exc).__name__}: {exc}"
events["main_exit_code"] = main_exit_code
events["error"] = error
Path(os.environ["WUYONG_TEST_BOOTSTRAP_RECORD"]).write_text(
    json.dumps(events, sort_keys=True),
    encoding="utf-8",
)
raise SystemExit(0)
""",
        encoding="utf-8",
    )
    python_wrapper.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
  */scripts/external_dependency_bootstrap.py)
    exec "$WUYONG_TEST_REAL_PYTHON" "$WUYONG_TEST_BOOTSTRAP_RECORDER" "$@"
    ;;
  *)
    exec "$WUYONG_TEST_REAL_PYTHON" "$@"
    ;;
esac
""",
        encoding="utf-8",
    )
    python_wrapper.chmod(0o755)
    return record_path, {
        "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
        "WUYONG_TEST_REAL_PYTHON": sys.executable,
        "WUYONG_TEST_BOOTSTRAP_RECORDER": str(recorder_path),
        "WUYONG_TEST_BOOTSTRAP_RECORD": str(record_path),
    }





def assert_true(condition: bool, message: str) -> None:

    if not condition:

        raise AssertionError(message)





def assert_installed_exact(root: Path, expected: list[str], context: str) -> None:

    actual = installed_skill_names(root)

    assert_true(

        actual == expected,

        f"{context} must install every registered skill exactly once\nexpected={expected}\nactual={actual}",

    )





def assert_no_wuyong_skills(root: Path, context: str) -> None:

    actual = installed_skill_names(root)

    assert_true(not actual, f"{context} must not contain wuyong-* skills, got {actual}")





def case_static_all_installers_have_scope_contract() -> None:
    installers = sorted(
        ROOT / name / "scripts" / platform_name / "install.sh"
        for platform_name in ("macos", "linux")
        for name in DISCOVERABLE_SKILLS
    )
    assert_true(installers, "expected at least one POSIX child installer")
    problems: list[str] = []
    required_patterns = (
        'scope="user"',
        'mode="link"',
        "--scope",
        "--scope=*",
        "AISKILL_SKILLS_ROOT",
        "codex-home",
        "Repo-scope install is intentionally not automatic.",
    )
    for installer in installers:
        text = installer.read_text(encoding="utf-8")
        for pattern in required_patterns:
            if pattern not in text:
                problems.append(f"{installer.relative_to(ROOT).as_posix()}: missing {pattern}")
    assert_true(not problems, "\n".join(problems))


def case_default_user_scope() -> None:

    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:

        tmpdir = Path(tmp)

        expected = expected_skill_names()

        run_install(tmpdir)

        assert_installed_exact(tmpdir / "home" / ".agents" / "skills", expected, "default install")

        assert_no_wuyong_skills(tmpdir / "codex-home" / "skills", "default install CODEX_HOME/skills")





def case_scope_user_ignores_codex_home() -> None:

    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:

        tmpdir = Path(tmp)

        expected = expected_skill_names()

        run_install(tmpdir, "--scope", "user", explicit_user_root=True)

        assert_installed_exact(tmpdir / "explicit-user-skills", expected, "--scope user install")

        assert_no_wuyong_skills(tmpdir / "home" / ".agents" / "skills", "--scope user fallback root")

        assert_no_wuyong_skills(tmpdir / "codex-home" / "skills", "--scope user CODEX_HOME/skills")





def case_scope_codex_home() -> None:

    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:

        tmpdir = Path(tmp)

        expected = expected_skill_names()

        run_install(tmpdir, "--scope", "codex-home")

        assert_installed_exact(tmpdir / "codex-home" / "skills", expected, "--scope codex-home install")

        assert_no_wuyong_skills(tmpdir / "home" / ".agents" / "skills", "--scope codex-home user root")





def case_scope_repo_is_readonly() -> None:

    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:

        tmpdir = Path(tmp)

        run_install(tmpdir, "--scope", "repo")

        assert_no_wuyong_skills(tmpdir / "home" / ".agents" / "skills", "--scope repo user root")

        assert_no_wuyong_skills(tmpdir / "codex-home" / "skills", "--scope repo CODEX_HOME/skills")


def case_default_root_installer_keeps_ralph_optional() -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-install-bootstrap-") as tmp:
        tmpdir = Path(tmp)
        record_path, env_overrides = write_bootstrap_recorder(tmpdir)
        expected = expected_skill_names()

        run_install(
            tmpdir,
            skip_external_dependencies=False,
            env_overrides=env_overrides,
        )

        record = json.loads(record_path.read_text(encoding="utf-8"))
        assert_true(record["main_exit_code"] == 0, f"bootstrap failed: {record}")
        assert_true(not record["error"], f"bootstrap recorder failed: {record}")
        assert_true("--provider" not in record["argv"], "default root install must not select an optional provider")
        assert_true(
            record["detect"] == ["cli-anything", "ralph-loop"],
            f"default bootstrap must perform bounded metadata detect: {record}",
        )
        assert_true(
            record["leases"] == ["cli-anything"],
            f"default bootstrap must not acquire a Ralph install lease: {record}",
        )
        assert_true(
            not record["execute_plans"],
            f"default bootstrap must not download or execute an optional provider plan: {record}",
        )
        assert_true(
            not record["runtime_smokes"],
            f"default bootstrap must not execute the Ralph runtime: {record}",
        )
        assert_true(
            record["home"] == str(tmpdir / "home")
            and record["codex_home"] == str(tmpdir / "codex-home"),
            f"bootstrap recorder escaped the isolated test roots: {record}",
        )
        assert_true(
            not (tmpdir / "codex-home" / "external-providers" / "ralph-loop").exists(),
            "default root install must not materialize a Ralph environment",
        )
        assert_installed_exact(
            tmpdir / "home" / ".agents" / "skills",
            expected,
            "default install with bootstrap recorder",
        )





def main() -> int:

    if sys.platform.startswith("win"):

        print("install scope selftest skipped on Windows POSIX runner")

        return 0

    if not shutil.which("bash"):

        raise AssertionError("bash is required for POSIX install scope selftest")

    case_static_all_installers_have_scope_contract()

    case_default_user_scope()

    case_scope_user_ignores_codex_home()

    case_scope_codex_home()

    case_scope_repo_is_readonly()

    case_default_root_installer_keeps_ralph_optional()

    print("install scope selftest passed")

    return 0





if __name__ == "__main__":

    raise SystemExit(main())
