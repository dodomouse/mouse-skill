#!/usr/bin/env python3
"""Cross-platform fake for the public Archify CLI receipt contract."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any


COMMANDS = ("render", "compare", "deliver", "preview", "validate", "visual-check", "guide", "doctor")
TYPES = ("architecture", "workflow", "sequence", "dataflow", "lifecycle")
CHECKS = (
    "single_svg",
    "finite_svg",
    "orthogonal_arrows",
    "label_route_clearance",
    "relationship_crossings",
    "relationship_corridors",
    "container_border_runs",
    "route_rhythm",
    "legend_clearance",
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def mode_for(command: str) -> str:
    key = f"FAKE_ARCHIFY_{command.upper().replace('-', '_')}_MODE"
    return os.environ.get(key, os.environ.get("FAKE_ARCHIFY_MODE", "success"))


def log_argv() -> None:
    destination = os.environ.get("FAKE_ARCHIFY_ARGV_LOG")
    if not destination:
        return
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(sys.argv[1:], ensure_ascii=False) + "\n")


def log_environment() -> None:
    destination = os.environ.get("FAKE_ARCHIFY_ENV_LOG")
    if not destination:
        return
    keys = (
        "PATH",
        "TEMP",
        "TMP",
        "FAKE_SECRET_TOKEN",
        "NODE_OPTIONS",
        "NODE_PATH",
        "UNRELATED_HOST_VARIABLE",
    )
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(
            json.dumps({key: os.environ.get(key) for key in keys}, ensure_ascii=False) + "\n"
        )


def option(args: list[str], name: str, default: str) -> str:
    for index, value in enumerate(args):
        if value == name and index + 1 < len(args):
            return args[index + 1]
        prefix = f"{name}="
        if value.startswith(prefix):
            return value[len(prefix):]
    return default


def emit(payload: dict[str, Any], *, mode: str, exit_code: int) -> int:
    if mode == "timeout":
        time.sleep(float(os.environ.get("FAKE_ARCHIFY_DELAY_SECONDS", "0.25")))
    if mode == "spawn-grandchild":
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            stdin=subprocess.DEVNULL,
            stdout=None,
            stderr=None,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        pid_file = os.environ.get("FAKE_ARCHIFY_GRANDCHILD_PID_FILE")
        if pid_file:
            Path(pid_file).write_text(f"{child.pid}\n", encoding="ascii")
        time.sleep(60)
    if mode == "oversized-output":
        print(json.dumps(payload, ensure_ascii=False))
        sys.stdout.write("S" * 65_536)
        sys.stdout.flush()
        sys.stderr.write("E" * 65_536)
        sys.stderr.flush()
        return exit_code
    if mode == "invalid-json":
        print("this is not a JSON receipt")
        return exit_code
    if mode == "mixed-json":
        print(json.dumps({"noise": True}))
        print(json.dumps(payload, ensure_ascii=False))
        return exit_code
    print(json.dumps(payload, ensure_ascii=False))
    return exit_code


def failure(command: str, diagram_type: str | None, message: str) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schemaVersion": 1,
        "ok": False,
        "command": command,
        "stage": "render" if command in {"validate", "deliver"} else "capture",
        "error": message,
        "diagnostics": [
            {
                "code": f"fake/{command}-failed",
                "severity": "error",
                "message": message,
                "subject": {"id": "fake-subject"},
                "evidence": {"fake": True},
                "supportedFixes": ["repair only the diagnosed fake subject"],
            }
        ],
    }
    if diagram_type is not None:
        payload["type"] = diagram_type
    return payload


def help_command(mode: str) -> int:
    commands = list(COMMANDS)
    types = list(TYPES)
    if mode == "missing-command":
        commands.remove("visual-check")
    if mode == "missing-type":
        types.remove("lifecycle")
    print("Usage:")
    for command in commands:
        print(f"  archify {command} <fake-arguments>")
    print("\nTypes:")
    print(f"  {', '.join(types)}")
    if mode == "oversized-output":
        sys.stdout.write("H" * 65_536)
        sys.stdout.flush()
    return 0


def doctor_command(mode: str) -> int:
    if mode == "failure":
        print("Archify is not ready.", file=sys.stderr)
        return 1
    print("Archify doctor\n\n[ok] Fake public CLI\n\nArchify is ready.")
    if mode == "oversized-output":
        sys.stdout.write("D" * 65_536)
        sys.stdout.flush()
    return 0


def validation_success(diagram_type: str, input_path: Path, quality: str) -> dict[str, Any]:
    return {
        "schemaVersion": 1,
        "ok": True,
        "command": "validate",
        "type": diagram_type,
        "input": str(input_path.resolve()),
        "checks": [{"name": name, "ok": True, "details": []} for name in CHECKS],
        "composition": {
            "schemaVersion": 1,
            "profile": quality,
            "status": "pass",
            "summary": {"errors": 0, "warnings": 0},
            "metrics": {},
            "suggestedLimits": {},
            "issues": [],
        },
    }


def validate_command(args: list[str], mode: str) -> int:
    diagram_type = args[0]
    input_path = Path(args[1])
    quality = option(args, "--quality", "standard")
    success = validation_success(diagram_type, input_path, quality)
    failed = failure("validate", diagram_type, "fake validation failed")
    if mode == "valid-failure":
        return emit(failed, mode=mode, exit_code=1)
    if mode == "exit-success-failure-receipt":
        return emit(failed, mode=mode, exit_code=0)
    if mode == "exit-failure-success-receipt":
        return emit(success, mode=mode, exit_code=1)
    if mode == "mutate-source":
        input_path.write_text('{"mutated":true}\n', encoding="utf-8")
    if mode == "command-mismatch":
        success["command"] = "deliver"
    elif mode == "type-mismatch":
        success["type"] = "workflow" if diagram_type != "workflow" else "architecture"
    elif mode == "schema-mismatch":
        success["schemaVersion"] = 99
    return emit(success, mode=mode, exit_code=0)


def deliver_command(args: list[str], mode: str) -> int:
    diagram_type = args[0]
    input_path = Path(args[1]).resolve()
    output_path = Path(args[2]).resolve()
    failed = failure("deliver", diagram_type, "fake delivery failed")
    failed.update({"input": str(input_path), "output": str(output_path)})
    if mode == "valid-failure":
        return emit(failed, mode=mode, exit_code=1)
    if mode == "exit-success-failure-receipt":
        return emit(failed, mode=mode, exit_code=0)

    source = input_path.read_bytes()
    artifact = b"<!doctype html><html><body>Fake Archify artifact</body></html>\n"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(artifact)
    quality = option(args, "--quality", "standard")
    success: dict[str, Any] = {
        "schemaVersion": 1,
        "ok": True,
        "command": "deliver",
        "type": diagram_type,
        "input": str(input_path),
        "output": str(output_path),
        "specification": {"sha256": sha256(source), "bytes": len(source)},
        "artifact": {"sha256": sha256(artifact), "bytes": len(artifact)},
        "validation": {
            "checksPassed": len(CHECKS),
            "checkCount": len(CHECKS),
            "compositionProfile": quality,
            "compositionStatus": "pass",
            "errors": 0,
            "warnings": 0,
        },
    }
    if mode == "identity-mismatch":
        success["artifact"]["sha256"] = "0" * 64
    elif mode == "output-mismatch":
        success["output"] = str(output_path.with_name("other.html"))
    elif mode == "command-mismatch":
        success["command"] = "validate"
    elif mode == "type-mismatch":
        success["type"] = "workflow" if diagram_type != "workflow" else "architecture"
    elif mode == "mutate-source":
        input_path.write_text('{"mutated":true}\n', encoding="utf-8")
    if mode == "exit-failure-success-receipt":
        return emit(success, mode=mode, exit_code=1)
    return emit(success, mode=mode, exit_code=0)


def visual_sidecars(output_path: Path, receipt: dict[str, Any], mode: str) -> None:
    stem = output_path.with_suffix("")
    base = output_path.parent / f"{stem.name}.visual-check"
    contact = Path(f"{base}.html")
    receipt_path = Path(f"{base}.json")
    contact.write_text("<!doctype html><title>Fake visual contact sheet</title>\n", encoding="utf-8")
    screenshots: list[dict[str, Any]] = []
    for width, height in ((1440, 900), (2048, 1320)):
        for theme in ("light", "dark"):
            image = Path(f"{base}.{width}x{height}.{theme}.png")
            image.write_bytes(f"fake png {width}x{height} {theme}\n".encode("ascii"))
            screenshots.append(
                {
                    "width": width,
                    "height": height,
                    "theme": theme,
                    "ok": True,
                    "overflowX": False,
                    "overflowY": False,
                    "file": image.name,
                }
            )
    receipt["captures"] = {"status": "pass", "screenshots": screenshots, "contactSheet": contact.name}
    receipt["sidecars"] = {"receipt": receipt_path.name, "contactSheet": contact.name}
    if mode == "missing-sidecar":
        contact.unlink()
    elif mode == "escaping-sidecar":
        receipt["sidecars"]["receipt"] = "../outside-visual-receipt.json"
    sidecar_receipt = json.loads(json.dumps(receipt))
    if mode == "receipt-mismatch":
        sidecar_receipt["visualReview"] = "complete"
    receipt_path.write_text(
        json.dumps(sidecar_receipt, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def visual_check_command(args: list[str], mode: str) -> int:
    output_path = Path(args[0]).resolve()
    if mode == "fail":
        payload = failure("visual-check", None, "fake visual check failed")
        payload.update({"status": "fail", "visualReview": "pending"})
        return emit(payload, mode=mode, exit_code=1)
    if mode == "skip":
        payload = failure("visual-check", None, "fake Chrome is unavailable")
        payload.update({"status": "skipped", "visualReview": "pending"})
        return emit(payload, mode=mode, exit_code=2)

    artifact = output_path.read_bytes()
    success: dict[str, Any] = {
        "schemaVersion": 1,
        "ok": True,
        "command": "visual-check",
        "status": "pass",
        "visualReview": "pending",
        "artifact": {"path": str(output_path), "sha256": sha256(artifact), "bytes": len(artifact)},
        "state": {"detail": "read", "motion": "still"},
        "chrome": {"status": "available", "executable": "fake-chrome"},
        "containment": {"status": "pass", "viewports": []},
    }
    visual_sidecars(output_path, success, mode)
    if mode == "mutate-artifact":
        output_path.write_text("mutated by fake visual-check\n", encoding="utf-8")
    if mode == "identity-mismatch":
        success["artifact"]["sha256"] = "0" * 64
    elif mode == "command-mismatch":
        success["command"] = "deliver"
    if mode == "exit-failure-success-receipt":
        return emit(success, mode=mode, exit_code=1)
    return emit(success, mode=mode, exit_code=0)


def compare_command(args: list[str], mode: str) -> int:
    diagram_type = args[0]
    base_path = Path(args[1]).resolve()
    head_path = Path(args[2]).resolve()
    output_path = Path(args[3]).resolve()
    failed = failure("compare", diagram_type, "fake comparison failed")
    if mode == "valid-failure":
        return emit(failed, mode=mode, exit_code=1)

    base = base_path.read_bytes()
    head = head_path.read_bytes()
    artifact = b"<!doctype html><html><body>Fake Archify comparison</body></html>\n"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(artifact)
    success: dict[str, Any] = {
        "schemaVersion": 1,
        "ok": True,
        "command": "compare",
        "type": diagram_type,
        "comparatorVersion": "fake-1",
        "canonicalVersion": "fake-1",
        "completeness": "complete",
        "proofLevel": "authored",
        "base": {
            "title": "base",
            "rawSha256": sha256(base),
            "bytes": len(base),
        },
        "head": {
            "title": "head",
            "rawSha256": sha256(head),
            "bytes": len(head),
        },
        "summary": {},
        "changes": {},
        "identity": {},
        "view": {},
        "limitations": [],
        "artifact": {"sha256": sha256(artifact), "bytes": len(artifact)},
        "validation": {
            "checksPassed": len(CHECKS),
            "checkCount": len(CHECKS),
            "baseComposition": "pass",
            "headComposition": "pass",
        },
    }
    if mode == "completeness-mismatch":
        success["completeness"] = "partial"
    elif mode == "source-mismatch":
        success["base"]["rawSha256"] = "0" * 64
    elif mode == "artifact-mismatch":
        success["artifact"]["sha256"] = "0" * 64
    elif mode == "mutate-base":
        base_path.write_text('{"mutated":true}\n', encoding="utf-8")

    receipt_path = (
        output_path.with_suffix(".receipt.json")
        if output_path.suffix
        else Path(f"{output_path}.receipt.json")
    )
    sidecar = json.loads(json.dumps(success))
    if mode == "sidecar-mismatch":
        sidecar["proofLevel"] = "different-from-stdout"
    receipt_path.write_text(
        json.dumps(sidecar, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    if mode == "exit-failure-success-receipt":
        return emit(success, mode=mode, exit_code=1)
    return emit(success, mode=mode, exit_code=0)


def main() -> int:
    log_argv()
    log_environment()
    args = sys.argv[1:]
    if not args:
        return help_command("success")
    command = args[0]
    if command in {"--help", "-h", "help"}:
        return help_command(mode_for("help"))
    mode = mode_for(command)
    if command == "doctor":
        return doctor_command(mode)
    if command == "validate":
        return validate_command(args[1:], mode)
    if command == "deliver":
        return deliver_command(args[1:], mode)
    if command == "visual-check":
        return visual_check_command(args[1:], mode)
    if command == "compare":
        return compare_command(args[1:], mode)
    print(f"Unsupported fake command: {command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
