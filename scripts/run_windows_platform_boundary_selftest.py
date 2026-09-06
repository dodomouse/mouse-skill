#!/usr/bin/env python3
"""Static guard for Windows healthcheck and platform boundary assumptions."""

from __future__ import annotations

import ast
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
BARE_PY_LAUNCHER = re.compile(r"^\s*py\s+-3(?:\s|$)")
BARE_PYTHON3 = re.compile(r"^\s*&?\s*python3(?:\s|\(|$)")
BARE_POWERSHELL = re.compile(r"^\s*&?\s*powershell(?:\.exe)?(?:\s|$)", re.IGNORECASE)
UNSAFE_PID_PROBE = re.compile(r"os\.kill\s*\([^,\n]+,\s*0\s*\)")
PID_PROBE_ALLOWLIST = {
    "scripts/run_windows_platform_boundary_selftest.py",
    "wuyong-task-wizard/internal-runtime/foundation/selftests/test_bounded_subprocess.py",
    "wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/process_liveness.py",
}


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _windows_condition(node: ast.expr) -> bool | None:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        result = _windows_condition(node.operand)
        return None if result is None else not result
    if not isinstance(node, ast.Compare) or len(node.ops) != 1 or len(node.comparators) != 1:
        return None
    left, right = node.left, node.comparators[0]
    if not isinstance(left, ast.Attribute) or not isinstance(left.value, ast.Name):
        return None
    actual = {("os", "name"): "nt", ("sys", "platform"): "win32"}.get((left.value.id, left.attr))
    if actual is None or not isinstance(right, ast.Constant) or not isinstance(right.value, str):
        return None
    if isinstance(node.ops[0], ast.Eq):
        return actual == right.value
    if isinstance(node.ops[0], ast.NotEq):
        return actual != right.value
    return None


def windows_reachable_pid_probes(text: str) -> list[int]:
    """Prove only literal platform branches; unknown conditions remain reachable."""
    unsafe: set[int] = set()

    def calls(node: ast.AST) -> None:
        for candidate in ast.walk(node):
            if (
                isinstance(candidate, ast.Call)
                and isinstance(candidate.func, ast.Attribute)
                and isinstance(candidate.func.value, ast.Name)
                and candidate.func.value.id == "os"
                and candidate.func.attr == "kill"
                and len(candidate.args) >= 2
                and isinstance(candidate.args[1], ast.Constant)
                and candidate.args[1].value == 0
            ):
                unsafe.add(candidate.lineno)

    def block(statements: list[ast.stmt]) -> bool:
        for statement in statements:
            if isinstance(statement, ast.If):
                calls(statement.test)
                condition = _windows_condition(statement.test)
                body_continues = block(statement.body) if condition is not False else False
                else_continues = block(statement.orelse) if condition is not True else False
                if not (body_continues or else_continues):
                    return False
            elif isinstance(statement, ast.Try):
                body_continues = block(statement.body)
                else_continues = block(statement.orelse) if body_continues else False
                for handler in statement.handlers:
                    if handler.type is not None:
                        calls(handler.type)
                handler_continues = [block(handler.body) for handler in statement.handlers]
                finally_continues = block(statement.finalbody)
                if not finally_continues or not (else_continues or any(handler_continues)):
                    return False
            elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                for decorator in statement.decorator_list:
                    calls(decorator)
                for parameter in getattr(statement, "type_params", []):
                    calls(parameter)
                if isinstance(statement, ast.ClassDef):
                    for expression in [*statement.bases, *statement.keywords]:
                        calls(expression)
                else:
                    calls(statement.args)
                    if statement.returns is not None:
                        calls(statement.returns)
                block(statement.body)
            elif isinstance(statement, (ast.With, ast.AsyncWith)):
                for item in statement.items:
                    calls(item.context_expr)
                    if item.optional_vars is not None:
                        calls(item.optional_vars)
                # An unknown __exit__/__aexit__ may suppress an exception,
                # including one raised while evaluating a return expression.
                block(statement.body)
            elif isinstance(statement, (ast.For, ast.AsyncFor, ast.While)):
                calls(statement.iter if isinstance(statement, (ast.For, ast.AsyncFor)) else statement.test)
                if isinstance(statement, (ast.For, ast.AsyncFor)):
                    calls(statement.target)
                block(statement.body)
                block(statement.orelse)
            else:
                calls(statement)
                if isinstance(statement, (ast.Return, ast.Raise)):
                    return False
        return True

    block(ast.parse(text).body)
    return sorted(unsafe)


def check_pid_probe_scanner() -> list[str]:
    cases = {
        "unprotected": ("os.kill(pid, 0)", True),
        "suppressed-raise": ("with contextlib.suppress(Exception):\n    raise RuntimeError()\nos.kill(pid, 0)", True),
        "suppressed-return-expression": ("def probe():\n    with contextlib.suppress(Exception):\n        return query()\n    os.kill(pid, 0)", True),
        "function-default": ("def probe(value=os.kill(pid, 0)):\n    pass", True),
        "function-keyword-default": ("def probe(*, value=os.kill(pid, 0)):\n    pass", True),
        "function-decorator": ("@factory(os.kill(pid, 0))\ndef probe():\n    pass", True),
        "function-annotation": ("def probe(value: factory(os.kill(pid, 0))):\n    pass", True),
        "class-base": ("class Probe(factory(os.kill(pid, 0))):\n    pass", True),
        "class-metaclass": ("class Probe(metaclass=factory(os.kill(pid, 0))):\n    pass", True),
        "exception-type": ("try:\n    query()\nexcept factory(os.kill(pid, 0)):\n    pass", True),
        "with-assignment-target": ("with context as target[os.kill(pid, 0)]:\n    pass", True),
        "for-assignment-target": ("for target[os.kill(pid, 0)] in values:\n    pass", True),
        "windows-path": ("if os.name == 'nt':\n    os.kill(pid, 0)", True),
        "unknown-platform": ("if platform_is_safe:\n    os.kill(pid, 0)", True),
        "posix-only": ("if os.name != 'nt':\n    os.kill(pid, 0)", False),
        "darwin-only": ("if sys.platform == 'darwin':\n    os.kill(pid, 0)", False),
        "windows-else": ("if os.name == 'nt':\n    pass\nelse:\n    os.kill(pid, 0)", False),
        "windows-early-return": ("def probe():\n    if os.name == 'nt':\n        return True\n    os.kill(pid, 0)", False),
        "incomplete-early-return": ("def probe():\n    if os.name == 'nt':\n        if handle:\n            return True\n    os.kill(pid, 0)", True),
        "windows-all-outcomes-return": ("def probe():\n    if os.name == 'nt':\n        try:\n            return query()\n        except Exception:\n            return None\n    os.kill(pid, 0)", False),
        "windows-exception-falls-through": ("def probe():\n    if os.name == 'nt':\n        try:\n            return query()\n        except Exception:\n            pass\n    os.kill(pid, 0)", True),
    }
    return [
        f"PID probe platform scanner failed its {name} contract"
        for name, (source, expected_unsafe) in cases.items()
        if bool(windows_reachable_pid_probes(source)) != expected_unsafe
    ]


def main() -> int:
    problems: list[str] = check_pid_probe_scanner()

    platform_installer = ROOT / "platform" / "windows" / "install.ps1"
    installer_text = platform_installer.read_text(encoding="utf-8-sig", errors="replace")
    if "--fix-codex-tui-keymap" not in installer_text or "$fixCodexTuiKeymap" not in installer_text:
        problems.append("platform/windows/install.ps1: missing explicit --fix-codex-tui-keymap opt-in switch")
    if not re.search(r"(?m)^\$fixCodexTuiKeymap\s*=\s*\$false", installer_text):
        problems.append("platform/windows/install.ps1: Codex TUI keymap guard must default to check-only")
    if re.search(r"(?m)^\$fixCodexTuiKeymap\s*=\s*\$true", installer_text):
        problems.append("platform/windows/install.ps1: Codex TUI keymap guard must not default to fix mode")
    if "--skip-codex-tui-keymap-check" not in installer_text or "$skipCodexTuiKeymapCheck" not in installer_text:
        problems.append("platform/windows/install.ps1: missing --skip-codex-tui-keymap-check escape hatch")
    if "$installerArgs" not in installer_text or "& $install @args" in installer_text:
        problems.append("platform/windows/install.ps1: wrapper-only keymap args must be stripped before invoking child installers")
    if "codex_tui_keymap_guard.py" not in installer_text or '"--format", "json"' not in installer_text:
        problems.append("platform/windows/install.ps1: must run codex_tui_keymap_guard.py in JSON check mode")
    if '"--fix"' not in installer_text or "if ($Fix)" not in installer_text:
        problems.append("platform/windows/install.ps1: --fix must be gated inside Invoke-CodexTuiKeymapGuard")
    if "Invoke-CodexTuiKeymapGuard -Fix:$fixCodexTuiKeymap" not in installer_text:
        problems.append("platform/windows/install.ps1: installer must pass only the explicit fix switch to the keymap guard")
    if "Write-Warning" not in installer_text or "--fix-codex-tui-keymap" not in installer_text:
        problems.append("platform/windows/install.ps1: check-only failure must tell users the explicit fix command")
    if "without --no-fix-codex-tui-keymap" in installer_text:
        problems.append("platform/windows/install.ps1: check-only warning must not imply fix is the default installer mode")

    selftest_paths = sorted(
        {
            *ROOT.glob("wuyong-*/scripts/windows/self-test.ps1"),
            *ROOT.glob("wuyong-*/scripts/self-test.ps1"),
            *ROOT.glob("wuyong-*/selftests/*.ps1"),
        }
    )
    for path in selftest_paths:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if BARE_PY_LAUNCHER.search(line):
                problems.append(f"{rel(path)}:{lineno}: use Invoke-Python3 instead of bare py -3")
            if BARE_PYTHON3.search(line):
                problems.append(f"{rel(path)}:{lineno}: use Invoke-Python3 instead of bare python3")
            if BARE_POWERSHELL.search(line):
                problems.append(f"{rel(path)}:{lineno}: avoid bare powershell; call the target script in the current PowerShell or probe pwsh/powershell fallback")
        if "$repoSelftest" in text and "Test-Path -LiteralPath $repoSelftest" not in text:
            problems.append(f"{rel(path)}: repo-level selftest must be optional after installation")
        if "function Invoke-Python3" in text and "Python command failed with exit code" not in text:
            problems.append(f"{rel(path)}: Invoke-Python3 must fail on non-zero Python exit codes")

    for path in sorted(ROOT.glob("scripts/run_worktree_*_selftest.py")):
        text = path.read_text(encoding="utf-8", errors="replace")
        body = "\n".join(text.splitlines()[1:])
        if '"python3"' in body or "'python3'" in body:
            problems.append(f"{rel(path)}: use sys.executable for subprocess Python calls")
        if "python3 -c" in body:
            problems.append(f"{rel(path)}: build inline Python validation commands from sys.executable")

    python_paths = sorted(list(ROOT.glob("scripts/**/*.py")) + list(ROOT.glob("wuyong-*/**/*.py")))
    for path in python_paths:
        relative = rel(path)
        text = path.read_text(encoding="utf-8", errors="replace")
        if relative in PID_PROBE_ALLOWLIST:
            if "OpenProcess" not in text or "GetExitCodeProcess" not in text:
                problems.append(f"{relative}: Windows pid liveness helper must use non-terminating OpenProcess/GetExitCodeProcess")
            continue
        if UNSAFE_PID_PROBE.search(text):
            try:
                unsafe_lines = windows_reachable_pid_probes(text)
            except SyntaxError as exc:
                problems.append(f"{relative}: cannot verify pid probe platform guard: {exc}")
                continue
            for lineno in unsafe_lines:
                problems.append(f"{relative}:{lineno}: do not use os.kill(pid, 0) for pid liveness; unsafe on Windows")

    if problems:
        print("FAIL windows platform boundary selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1

    print("PASS windows platform boundary selftest")
    print("checked: Windows installer Codex TUI keymap guard, self-test Python launcher fallback, worktree selftest Python command portability, safe pid liveness probes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
