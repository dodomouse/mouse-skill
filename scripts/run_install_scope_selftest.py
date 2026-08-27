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

GRAPH_IR_CONSUMERS = (
    "wuyong-code-map",
    "wuyong-business-map",
    "wuyong-business-knowledge",
)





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


def case_standalone_copy_requires_graph_ir_owner() -> None:
    platform_name = "macos" if sys.platform == "darwin" else "linux"
    for skill_name in GRAPH_IR_CONSUMERS:
        with tempfile.TemporaryDirectory(prefix="aiskill-copy-dependency-") as tmp:
            tmpdir = Path(tmp)
            skills_root = tmpdir / "skills"
            env = os.environ.copy()
            env["AISKILL_SKILLS_ROOT"] = str(skills_root)
            result = subprocess.run(
                [
                    "bash",
                    str(ROOT / skill_name / "scripts" / platform_name / "install.sh"),
                    "--scope",
                    "user",
                    "--copy",
                ],
                cwd=ROOT,
                env=env,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
            assert_true(result.returncode != 0, f"{skill_name} standalone copy must fail closed")
            assert_true(
                "requires wuyong-task-wizard in the same skills root" in result.stderr,
                f"{skill_name} standalone copy must explain the Graph IR dependency: {result.stderr}",
            )
            assert_true(
                not (skills_root / skill_name).exists(),
                f"{skill_name} standalone copy must not create a broken install",
            )


def case_standalone_link_only_requires_graph_ir_for_copy_fallback() -> None:
    platform_name = "macos" if sys.platform == "darwin" else "linux"
    for skill_name in GRAPH_IR_CONSUMERS:
        installer = ROOT / skill_name / "scripts" / platform_name / "install.sh"

        with tempfile.TemporaryDirectory(prefix="aiskill-link-without-owner-") as tmp:
            tmpdir = Path(tmp)
            skills_root = tmpdir / "skills"
            installed = skills_root / skill_name
            installed.mkdir(parents=True)
            (installed / "old-install.sentinel").write_text("preserve until replacement", encoding="utf-8")
            env = os.environ.copy()
            env["AISKILL_SKILLS_ROOT"] = str(skills_root)
            result = subprocess.run(
                ["bash", str(installer), "--scope", "user", "--link"],
                cwd=ROOT,
                env=env,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
            assert_true(
                result.returncode == 0,
                f"{skill_name} link install must not require an installed Graph IR owner: "
                f"stdout={result.stdout} stderr={result.stderr}",
            )
            assert_true(installed.is_symlink(), f"{skill_name} must install as a symlink")
            assert_true(
                installed.resolve() == (ROOT / skill_name).resolve(),
                f"{skill_name} link target must remain the source checkout",
            )

        with tempfile.TemporaryDirectory(prefix="aiskill-link-fallback-dependency-") as tmp:
            tmpdir = Path(tmp)
            skills_root = tmpdir / "skills"
            installed = skills_root / skill_name
            installed.mkdir(parents=True)
            sentinel = installed / "old-install.sentinel"
            sentinel.write_text("must survive failed fallback", encoding="utf-8")
            shim_dir = tmpdir / "bin"
            shim_dir.mkdir()
            ln_shim = shim_dir / "ln"
            ln_shim.write_text("#!/usr/bin/env sh\nexit 1\n", encoding="utf-8")
            ln_shim.chmod(0o755)
            env = os.environ.copy()
            env["AISKILL_SKILLS_ROOT"] = str(skills_root)
            env["PATH"] = str(shim_dir) + os.pathsep + env.get("PATH", "")
            result = subprocess.run(
                ["bash", str(installer), "--scope", "user", "--link"],
                cwd=ROOT,
                env=env,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
            assert_true(result.returncode != 0, f"{skill_name} missing-owner fallback must fail closed")
            assert_true(
                "requires wuyong-task-wizard in the same skills root" in result.stderr,
                f"{skill_name} missing-owner fallback must explain the dependency: {result.stderr}",
            )
            assert_true(
                sentinel.read_text(encoding="utf-8") == "must survive failed fallback",
                f"{skill_name} failed fallback must preserve the previous install",
            )
            assert_true(
                not list(skills_root.glob(f".{skill_name}.install.*"))
                and not list(skills_root.glob(f".{skill_name}.staging.*")),
                f"{skill_name} failed fallback must clean its staging directory",
            )


def case_install_transaction_rolls_back_and_stale_state_fails_closed() -> None:
    platform_name = "macos" if sys.platform == "darwin" else "linux"
    real_mv = shutil.which("mv")
    assert_true(real_mv is not None, "mv is required for installer rollback regression")
    for skill_name in GRAPH_IR_CONSUMERS:
        installer = ROOT / skill_name / "scripts" / platform_name / "install.sh"
        with tempfile.TemporaryDirectory(prefix="aiskill-install-rollback-") as tmp:
            tmpdir = Path(tmp)
            skills_root = tmpdir / "skills"
            installed = skills_root / skill_name
            installed.mkdir(parents=True)
            sentinel = installed / "old-install.sentinel"
            sentinel.write_text("must survive promotion failure", encoding="utf-8")
            shim_dir = tmpdir / "bin"
            shim_dir.mkdir()
            counter = tmpdir / "mv-count"
            mv_shim = shim_dir / "mv"
            mv_shim.write_text(
                "#!/usr/bin/env sh\n"
                f"counter='{counter}'\n"
                "count=0\n"
                "if [ -f \"$counter\" ]; then count=$(sed -n '1p' \"$counter\"); fi\n"
                "count=$((count + 1))\n"
                "printf '%s\\n' \"$count\" > \"$counter\"\n"
                "if [ \"$count\" -eq 2 ]; then exit 73; fi\n"
                f"exec '{real_mv}' \"$@\"\n",
                encoding="utf-8",
            )
            mv_shim.chmod(0o755)
            env = os.environ.copy()
            env["AISKILL_SKILLS_ROOT"] = str(skills_root)
            env["PATH"] = str(shim_dir) + os.pathsep + env.get("PATH", "")
            result = subprocess.run(
                ["bash", str(installer), "--scope", "user", "--link"],
                cwd=ROOT,
                env=env,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
            assert_true(result.returncode == 73, f"{skill_name} must expose promotion failure")
            assert_true(
                sentinel.read_text(encoding="utf-8") == "must survive promotion failure",
                f"{skill_name} must restore the previous install after promotion failure",
            )
            assert_true(not list(skills_root.glob(f".{skill_name}.*")), f"{skill_name} transaction debris remains")

        with tempfile.TemporaryDirectory(prefix="aiskill-install-cleanup-failure-") as tmp:
            tmpdir = Path(tmp)
            skills_root = tmpdir / "skills"
            installed = skills_root / skill_name
            installed.mkdir(parents=True)
            sentinel = installed / "old-install.sentinel"
            sentinel.write_text("must survive cleanup failure", encoding="utf-8")
            shim_dir = tmpdir / "bin"
            shim_dir.mkdir()
            counter = tmpdir / "mv-count"
            mv_shim = shim_dir / "mv"
            mv_shim.write_text(
                "#!/usr/bin/env sh\n"
                f"counter='{counter}'\n"
                "count=0\n"
                "if [ -f \"$counter\" ]; then count=$(sed -n '1p' \"$counter\"); fi\n"
                "count=$((count + 1))\n"
                "printf '%s\\n' \"$count\" > \"$counter\"\n"
                "if [ \"$count\" -eq 2 ]; then exit 73; fi\n"
                f"exec '{real_mv}' \"$@\"\n",
                encoding="utf-8",
            )
            mv_shim.chmod(0o755)
            rm_shim = shim_dir / "rm"
            rm_shim.write_text("#!/usr/bin/env sh\nexit 42\n", encoding="utf-8")
            rm_shim.chmod(0o755)
            env = os.environ.copy()
            env["AISKILL_SKILLS_ROOT"] = str(skills_root)
            env["PATH"] = str(shim_dir) + os.pathsep + env.get("PATH", "")
            result = subprocess.run(
                ["bash", str(installer), "--scope", "user", "--link"],
                cwd=ROOT,
                env=env,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
            assert_true(result.returncode == 73, f"{skill_name} cleanup failure must preserve promotion rc")
            assert_true(
                sentinel.read_text(encoding="utf-8") == "must survive cleanup failure",
                f"{skill_name} cleanup failure must keep the restored previous install",
            )
            assert_true(
                (skills_root / f".{skill_name}.install.lock").is_dir(),
                f"{skill_name} cleanup failure must preserve the fail-closed lock",
            )
            assert_true(
                len(list(skills_root.glob(f".{skill_name}.staging.*"))) == 1,
                f"{skill_name} cleanup failure must preserve one recovery staging directory",
            )
            assert_true(
                not (skills_root / f".{skill_name}.install.backup").exists(),
                f"{skill_name} restored backup must not remain after cleanup failure",
            )
            assert_true(
                "Installer cleanup failed; recovery staging was preserved" in result.stderr
                and "Installer lock was preserved for fail-closed recovery" in result.stderr,
                f"{skill_name} cleanup failure must report recovery evidence: {result.stderr}",
            )

        for state_name, message in (
            (f".{skill_name}.install.lock", "Active or stale installer lock"),
            (f".{skill_name}.install.backup", "Previous installer backup"),
            (f".{skill_name}.staging.orphan", "Previous installer staging"),
        ):
            with tempfile.TemporaryDirectory(prefix="aiskill-install-stale-") as tmp:
                skills_root = Path(tmp) / "skills"
                installed = skills_root / skill_name
                installed.mkdir(parents=True)
                sentinel = installed / "old-install.sentinel"
                sentinel.write_text("preserve on stale state", encoding="utf-8")
                (skills_root / state_name).mkdir()
                env = os.environ.copy()
                env["AISKILL_SKILLS_ROOT"] = str(skills_root)
                result = subprocess.run(
                    ["bash", str(installer), "--scope", "user", "--link"],
                    cwd=ROOT,
                    env=env,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    capture_output=True,
                    check=False,
                )
                assert_true(result.returncode != 0, f"{skill_name} must reject {state_name}")
                assert_true(message in result.stderr, f"{skill_name} must explain {state_name}: {result.stderr}")
                assert_true(sentinel.is_file(), f"{skill_name} stale state must preserve the existing install")


def case_root_copy_closes_graph_ir_dependency() -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-root-copy-") as tmp:
        tmpdir = Path(tmp)
        run_install(tmpdir, "--copy")
        skills_root = tmpdir / "home" / ".agents" / "skills"
        assert_installed_exact(skills_root, expected_skill_names(), "root --copy install")
        graph_ir = (
            skills_root
            / "wuyong-task-wizard"
            / "internal-runtime"
            / "graph-ir"
            / "unified_graph_ir.py"
        )
        assert_true(graph_ir.is_file(), "root --copy install must include canonical Graph IR")

        code_map_selftest = subprocess.run(
            ["bash", str(skills_root / "wuyong-code-map" / "scripts" / "self-test.sh")],
            cwd=tmpdir,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        assert_true(
            code_map_selftest.returncode == 0,
            "installed Code Map selftest must not require repository-root harnesses: "
            f"stdout={code_map_selftest.stdout} stderr={code_map_selftest.stderr}",
        )

        for skill_name, relative_selftest in (
            ("wuyong-business-map", "scripts/business_graph_ir_adapter_selftest.py"),
            ("wuyong-business-knowledge", "scripts/business_knowledge_selftest.py"),
        ):
            result = subprocess.run(
                [sys.executable, str(skills_root / skill_name / relative_selftest)],
                cwd=tmpdir,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
            assert_true(
                result.returncode == 0,
                f"root --copy Graph IR smoke failed for {skill_name}: "
                f"stdout={result.stdout} stderr={result.stderr}",
            )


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

    case_standalone_copy_requires_graph_ir_owner()

    case_standalone_link_only_requires_graph_ir_for_copy_fallback()

    case_install_transaction_rolls_back_and_stale_state_fails_closed()

    case_root_copy_closes_graph_ir_dependency()

    case_default_root_installer_keeps_ralph_optional()

    print("install scope selftest passed")

    return 0





if __name__ == "__main__":

    raise SystemExit(main())
