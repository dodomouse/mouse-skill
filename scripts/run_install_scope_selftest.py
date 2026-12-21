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

    env.pop("CLAUDE_CONFIG_DIR", None)

    env.pop("GEMINI_CLI_HOME", None)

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
    """Record the root-to-Manager CLI without installing Providers or resources."""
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
import urllib.request
from pathlib import Path
from unittest import mock

target = Path(sys.argv[1]).resolve()
forwarded = sys.argv[2:]
# Match Python's real script entry import root for Manager support modules.
sys.path.insert(0, str(target.parent))
spec = importlib.util.spec_from_file_location("provider_manager_install_scope_recorder", target)
if spec is None or spec.loader is None:
    raise SystemExit("cannot load Provider Manager")
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

events = {
    "fixture": "root-to-Manager CLI only; no Provider or Skill installation",
    "target": str(target),
    "argv": forwarded,
    "install_calls": [],
    "design_resource_calls": [],
    "subprocess_calls": [],
    "network_calls": [],
    "codex_home": os.environ["CODEX_HOME"],
    "home": os.environ["HOME"],
}

def record_install(args):
    events["install_calls"].append(vars(args))
    manifest = module.legacy_adapter_module().load_manifest()
    events["required_legacy_providers"] = [row["id"] for row in manifest["providers"] if row["required"]]
    events["optional_legacy_providers"] = [row["id"] for row in manifest["providers"] if not row["required"]]
    return {"status": "fixture-only", "install_performed": False}

def record_design_resources(args, action):
    events["design_resource_calls"].append({
        "action": action,
        "scope": args.scope,
        "target_root": args.target_root,
        "install_skills": args.install_skills,
        "offline": args.offline,
        "offline_cache": args.offline_cache,
    })
    return {"status": "fixture-only", "install_performed": False}

def reject_subprocess(argv, *args, **kwargs):
    events["subprocess_calls"].append(str(argv))
    raise AssertionError("scope CLI recorder must not execute any Provider or installer subprocess")

def reject_network(request, *args, **kwargs):
    events["network_calls"].append(getattr(request, "full_url", str(request)))
    raise AssertionError("scope CLI recorder must not access the network")

sys.argv = [str(target), *forwarded]
main_exit_code = 97
error = ""
try:
    with mock.patch.object(module, "install", record_install), \
         mock.patch.object(module.subprocess, "Popen", reject_subprocess), \
         mock.patch.object(urllib.request, "urlopen", reject_network):
        # Prove a missing resource mock fails before performing network I/O.
        negative_root = Path(os.environ["WUYONG_TEST_BOOTSTRAP_RECORD"]).resolve().parent / "network-negative-control"
        negative_args = module.build_parser().parse_args([
            "--install-skills", "--target-root", str(negative_root),
        ])
        try:
            module._diagram_design_resources(negative_args, "install")
        except AssertionError as exc:
            events["network_guard_negative_control"] = {
                "error": str(exc), "network_calls": list(events["network_calls"]),
            }
        else:
            raise AssertionError("scope CLI network negative control did not reject a real resource request")
        events["network_calls"].clear()
        with mock.patch.object(module, "_diagram_design_resources", record_design_resources):
            main_exit_code = module.main()
except BaseException as exc:
    error = f"{type(exc).__name__}: {exc}"
events["main_exit_code"] = main_exit_code
events["error"] = error
Path(os.environ["WUYONG_TEST_BOOTSTRAP_RECORD"]).write_text(
    json.dumps(events, sort_keys=True),
    encoding="utf-8",
)
raise SystemExit(main_exit_code)
""",
        encoding="utf-8",
    )
    python_wrapper.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
  */scripts/provider_manager.py)
    exec "$WUYONG_TEST_REAL_PYTHON" "$WUYONG_TEST_BOOTSTRAP_RECORDER" "$@"
    ;;
  */scripts/external_dependency_bootstrap.py)
    echo "root installer must use the canonical Provider Manager entry" >&2
    exit 97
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
        "claude-home",
        "gemini-home",
        "CLAUDE_CONFIG_DIR",
        "GEMINI_CLI_HOME",
        "Repo-scope install is intentionally not automatic.",
    )
    for installer in installers:
        text = installer.read_text(encoding="utf-8")
        if installer in {
            ROOT / name / "scripts/macos/install.sh"
            for name in ("wuyong-code-review", "wuyong-vedio", "wuyong-voice")
        }:
            # This fixed macOS entry delegates to the same Skill's POSIX
            # implementation. Verify the complete wrapper and its target,
            # rather than requiring a second copy of the scope parser.
            expected_wrapper = (
                '#!/usr/bin/env bash',
                'set -euo pipefail',
                'script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"',
                'exec bash "$script_dir/../linux/install.sh" "$@"',
            )
            if tuple(line.strip() for line in text.splitlines() if line.strip()) != expected_wrapper:
                problems.append(f"{installer.relative_to(ROOT).as_posix()}: invalid same-Skill scope delegation")
                continue
            delegate = installer.parent.parent / "linux/install.sh"
            assert_true(delegate.is_file() and not delegate.is_symlink(), "scope delegate must be the direct same-Skill Linux installer")
            text = delegate.read_text(encoding="utf-8")
        for pattern in required_patterns:
            if pattern not in text:
                problems.append(f"{installer.relative_to(ROOT).as_posix()}: missing {pattern}")
        if installer.name == "install.sh" and 'exec bash "$script_dir/../linux/install.sh" "$@"' not in text:
            if "Codex, Claude Code, or Gemini" not in text:
                problems.append(f"{installer.relative_to(ROOT).as_posix()}: missing multi-host guidance")
    assert_true(not problems, "\n".join(problems))


def case_macos_scope_wrapper_preserves_arguments() -> None:
    artifacts = ROOT / "codex_artifact"
    artifacts.mkdir(exist_ok=True)
    assert_true(not artifacts.is_symlink(), "scope fixture artifact root must be direct")
    with tempfile.TemporaryDirectory(prefix="macos-scope-wrapper-", dir=artifacts) as temporary:
        root = Path(temporary).resolve(strict=True)
        environment = {**os.environ, "HOME": str(root / "home"), "CODEX_HOME": str(root / "codex"),
                       "AISKILL_SKILLS_ROOT": str(root / "skills")}
        installer = ROOT / "wuyong-code-review/scripts/macos/install.sh"
        for arguments, expected_exit in ((["--scope", "repo"], 0), (["--scope=repo"], 0),
                                         (["--scope", "unsupported"], 2), (["--unrecognized-scope-argument"], 2)):
            result = subprocess.run(["bash", str(installer), *arguments], cwd=root, env=environment,
                                    capture_output=True, text=True, timeout=30, check=False)
            assert_true(result.returncode == expected_exit, f"macOS scope wrapper changed {arguments}: {result.stderr}")
            if expected_exit == 0:
                assert_true("Repo-scope install is intentionally not automatic." in result.stdout,
                            "macOS wrapper did not execute the real repo-scope branch")
            assert_true(not list(root.iterdir()), "read-only scope wrapper invocation wrote its isolated roots")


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

        assert_no_wuyong_skills(tmpdir / "home" / ".claude" / "skills", "--scope codex-home claude root")

        assert_no_wuyong_skills(tmpdir / "home" / ".gemini" / "skills", "--scope codex-home gemini root")


def case_scope_claude_home() -> None:
    expected = expected_skill_names()
    with tempfile.TemporaryDirectory(prefix="aiskill-install-claude-default-") as tmp:
        tmpdir = Path(tmp)
        run_install(tmpdir, "--scope", "claude-home")
        assert_installed_exact(tmpdir / "home" / ".claude" / "skills", expected, "--scope claude-home default install")
        assert_no_wuyong_skills(tmpdir / "home" / ".agents" / "skills", "--scope claude-home user root")
        assert_no_wuyong_skills(tmpdir / "codex-home" / "skills", "--scope claude-home CODEX_HOME/skills")
        assert_no_wuyong_skills(tmpdir / "home" / ".gemini" / "skills", "--scope claude-home gemini root")

    with tempfile.TemporaryDirectory(prefix="aiskill-install-claude-explicit-") as tmp:
        tmpdir = Path(tmp)
        explicit_claude = tmpdir / "claude-config"
        run_install(
            tmpdir,
            "--scope",
            "claude-home",
            env_overrides={"CLAUDE_CONFIG_DIR": str(explicit_claude)},
        )
        assert_installed_exact(explicit_claude / "skills", expected, "--scope claude-home CLAUDE_CONFIG_DIR install")
        assert_no_wuyong_skills(tmpdir / "home" / ".claude" / "skills", "--scope claude-home fallback root")
        assert_no_wuyong_skills(tmpdir / "home" / ".agents" / "skills", "--scope claude-home user root")


def case_scope_gemini_home() -> None:
    expected = expected_skill_names()
    with tempfile.TemporaryDirectory(prefix="aiskill-install-gemini-default-") as tmp:
        tmpdir = Path(tmp)
        run_install(tmpdir, "--scope", "gemini-home")
        assert_installed_exact(tmpdir / "home" / ".gemini" / "skills", expected, "--scope gemini-home default install")
        assert_no_wuyong_skills(tmpdir / "home" / ".agents" / "skills", "--scope gemini-home user root")
        assert_no_wuyong_skills(tmpdir / "codex-home" / "skills", "--scope gemini-home CODEX_HOME/skills")
        assert_no_wuyong_skills(tmpdir / "home" / ".claude" / "skills", "--scope gemini-home claude root")

    with tempfile.TemporaryDirectory(prefix="aiskill-install-gemini-explicit-") as tmp:
        tmpdir = Path(tmp)
        explicit_gemini = tmpdir / "gemini-cli-home"
        run_install(
            tmpdir,
            "--scope",
            "gemini-home",
            env_overrides={"GEMINI_CLI_HOME": str(explicit_gemini)},
        )
        assert_installed_exact(explicit_gemini / "skills", expected, "--scope gemini-home GEMINI_CLI_HOME install")
        assert_no_wuyong_skills(tmpdir / "home" / ".gemini" / "skills", "--scope gemini-home fallback root")
        assert_no_wuyong_skills(tmpdir / "home" / ".agents" / "skills", "--scope gemini-home user root")


def case_child_installers_claude_and_gemini_scopes() -> None:
    platform_name = "macos" if sys.platform == "darwin" else "linux"
    for scope_name, env_var, dot_dir in (
        ("claude-home", "CLAUDE_CONFIG_DIR", ".claude"),
        ("gemini-home", "GEMINI_CLI_HOME", ".gemini"),
    ):
        for explicit in (False, True):
            with tempfile.TemporaryDirectory(prefix=f"aiskill-child-{scope_name}-") as tmp:
                tmpdir = Path(tmp)
                home_dir = tmpdir / "home"
                home_dir.mkdir(parents=True, exist_ok=True)
                explicit_root = tmpdir / f"explicit-{scope_name}"
                env = os.environ.copy()
                env["HOME"] = str(home_dir)
                env["CODEX_HOME"] = str(tmpdir / "codex-home")
                env["WUYONG_SKIP_EXTERNAL_DEPENDENCIES"] = "1"
                env.pop("AISKILL_SKILLS_ROOT", None)
                env.pop("CLAUDE_CONFIG_DIR", None)
                env.pop("GEMINI_CLI_HOME", None)
                if explicit:
                    env[env_var] = str(explicit_root)
                    expected_root = explicit_root / "skills"
                else:
                    expected_root = home_dir / dot_dir / "skills"

                ordered_skills = ["wuyong-task-wizard"] + [
                    name for name in DISCOVERABLE_SKILLS if name != "wuyong-task-wizard"
                ]
                for idx, skill_name in enumerate(ordered_skills):
                    installer = ROOT / skill_name / "scripts" / platform_name / "install.sh"
                    scope_args = [f"--scope={scope_name}"] if idx % 2 else ["--scope", scope_name]
                    result = subprocess.run(
                        ["bash", str(installer), *scope_args, "--link"],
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
                        f"child installer {skill_name} ({scope_name}, explicit={explicit}) failed: "
                        f"stdout={result.stdout} stderr={result.stderr}",
                    )
                assert_installed_exact(
                    expected_root,
                    sorted(DISCOVERABLE_SKILLS),
                    f"child installers {scope_name} (explicit={explicit})",
                )
                if explicit:
                    assert_no_wuyong_skills(
                        home_dir / dot_dir / "skills",
                        f"child installers {scope_name} fallback root when {env_var} is set",
                    )
                assert_no_wuyong_skills(
                    home_dir / ".agents" / "skills",
                    f"child installers {scope_name} user root",
                )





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


def case_default_root_installer_selects_only_active_legacy_provider() -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-install-bootstrap-") as tmp:
        tmpdir = Path(tmp)
        record_path, env_overrides = write_bootstrap_recorder(tmpdir)
        run_install(
            tmpdir,
            skip_external_dependencies=False,
            env_overrides=env_overrides,
        )

        record = json.loads(record_path.read_text(encoding="utf-8"))
        assert_true(record["main_exit_code"] == 0, f"Provider Manager CLI fixture failed: {record}")
        assert_true(not record["error"], f"Provider Manager CLI recorder failed: {record}")
        assert_true(record["target"] == str((ROOT / "scripts/provider_manager.py").resolve()), "root installer did not call the formal Manager")
        assert_true(
            record["argv"] == ["--mode", "ensure", "--scope", "user", "--format", "text", "--install-skills", "--install-mode", "link"],
            f"default root installer changed its Manager scope/mode/Skill contract: {record}",
        )
        assert_true("--provider" not in record["argv"], "default root install must not select an optional provider")
        assert_true(len(record["install_calls"]) == 1, f"root install must dispatch Manager install exactly once: {record}")
        assert_true(
            record["design_resource_calls"] == [{
                "action": "install", "scope": "user", "target_root": None,
                "install_skills": True, "offline": False, "offline_cache": None,
            }],
            f"root install must request the default Diagram Design resource action: {record}",
        )
        parsed = record["install_calls"][0]
        assert_true(
            parsed["mode"] == "ensure" and parsed["scope"] == "user" and parsed["install_skills"] is True
            and parsed["install_mode"] == "link" and parsed["skip_legacy_providers"] is False,
            f"formal Manager parser changed root defaults: {record}",
        )
        assert_true(
            record["required_legacy_providers"] == ["cli-anything"] and record["optional_legacy_providers"] == [],
            f"canonical legacy manifest changed the default required/optional boundary: {record}",
        )
        assert_true(
            not record["subprocess_calls"],
            f"scope CLI fixture must not install Providers or execute their runtimes: {record}",
        )
        negative = record["network_guard_negative_control"]
        assert_true(
            negative["error"] == "scope CLI recorder must not access the network"
            and len(negative["network_calls"]) == 1
            and negative["network_calls"][0].startswith("https://codeload.github.com/cathrynlavery/diagram-design/zip/"),
            f"scope CLI fixture must reject an unmocked resource download: {record}",
        )
        assert_true(not record["network_calls"], f"scope CLI fixture attempted network access: {record}")
        assert_true(
            record["home"] == str(tmpdir / "home")
            and record["codex_home"] == str(tmpdir / "codex-home"),
            f"bootstrap recorder escaped the isolated test roots: {record}",
        )
        assert_true(
            not (tmpdir / "codex-home" / "external-providers").exists(),
            "default root install must not materialize retired provider environments",
        )
        assert_true(
            not (tmpdir / "home" / ".agents" / "skills" / ".wuyong-diagram-design").exists(),
            "root-to-Manager CLI recorder must not install Diagram Design resources",
        )
        assert_no_wuyong_skills(
            tmpdir / "home" / ".agents" / "skills",
            "root-to-Manager CLI recorder must not pretend to install Skills",
        )





def main() -> int:

    if sys.platform.startswith("win"):

        print("install scope selftest skipped on Windows POSIX runner")

        return 0

    if not shutil.which("bash"):

        raise AssertionError("bash is required for POSIX install scope selftest")

    case_static_all_installers_have_scope_contract()

    case_macos_scope_wrapper_preserves_arguments()

    case_default_user_scope()

    case_scope_user_ignores_codex_home()

    case_scope_codex_home()

    case_scope_claude_home()

    case_scope_gemini_home()

    case_child_installers_claude_and_gemini_scopes()

    case_scope_repo_is_readonly()

    case_standalone_copy_requires_graph_ir_owner()

    case_standalone_link_only_requires_graph_ir_for_copy_fallback()

    case_install_transaction_rolls_back_and_stale_state_fails_closed()

    case_root_copy_closes_graph_ir_dependency()

    case_default_root_installer_selects_only_active_legacy_provider()

    print("install scope selftest passed")

    return 0





if __name__ == "__main__":

    raise SystemExit(main())
