#!/usr/bin/env python3
"""Cross-platform fake for the public Archify CLI receipt contract."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any


COMMANDS = ("render", "compare", "deliver", "export", "preview", "validate", "visual-check", "guide", "doctor")
TYPES = ("architecture", "workflow", "sequence", "dataflow", "lifecycle")
SEMANTIC_COLLECTIONS = {
    "architecture": "components",
    "workflow": "nodes",
    "sequence": "participants",
    "dataflow": "nodes",
    "lifecycle": "states",
}
RELATIONSHIP_COLLECTIONS = {
    "architecture": "connections",
    "workflow": "edges",
    "sequence": "messages",
    "dataflow": "flows",
    "lifecycle": "transitions",
}
ONE_PIXEL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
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
OBJECTIVE_CHECKS = (
    "semantic-inventory",
    "valid-svg",
    "node-bounds",
    "node-overlaps",
    "text-clip-overflow",
    "edge-crosses-unrelated-node",
    "arrowheads-present",
    "canvas-utilization",
    "minimum-font-size",
    "critical-labels-visible",
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


SEMANTIC_WHITESPACE_RE = re.compile(
    "[\u0009-\u000d\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]+"
)


def semantic_text(value: Any, limit: int = 240) -> str:
    normalized = SEMANTIC_WHITESPACE_RE.sub(
        " ",
        str(value if value is not None else ""),
    ).strip(" ")
    return "".join(list(normalized)[:limit])


def semantic_fingerprint(records: list[list[str]]) -> str:
    def encode(record: list[str]) -> str:
        return json.dumps(record, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    normalized = [
        [str(value if value is not None else "") for value in record]
        for record in records
    ]
    ordered = sorted(
        normalized,
        key=lambda record: encode(record).encode("utf-16-be", "surrogatepass"),
    )
    return sha256(
        json.dumps(
            ordered,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    )


def bound_inventory(receipt: dict[str, Any]) -> dict[str, Any]:
    diagram_type = str(receipt["type"])
    source_path = Path(str(receipt["input"]))
    source_payload = source_path.read_bytes()
    source = json.loads(source_payload.decode("utf-8"))
    nodes = source[SEMANTIC_COLLECTIONS[diagram_type]]
    edges = source[RELATIONSHIP_COLLECTIONS[diagram_type]]
    node_records = sorted(
        [[semantic_text(item.get("id"), 120), semantic_text(item.get("label"))] for item in nodes]
    )
    edge_records = sorted(
        [
            [
                str(index),
                semantic_text(item.get("id"), 120) if item.get("id") is not None else "",
                semantic_text(item.get("from"), 120),
                semantic_text(item.get("to"), 120),
                semantic_text(item.get("label")) if item.get("label") is not None else "",
            ]
            for index, item in enumerate(edges)
        ]
    )
    return {
        "diagramType": diagram_type,
        "nodeCount": len(nodes),
        "edgeCount": len(edges),
        "criticalLabelCount": len(nodes) + sum(bool(semantic_text(item.get("label"))) for item in edges),
        "nodeFingerprint": semantic_fingerprint(node_records),
        "edgeFingerprint": semantic_fingerprint(edge_records),
        "specification": {
            "file": source_path.name,
            "bytes": len(source_payload),
            "sha256": sha256(source_payload),
        },
    }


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
    if mode == "invalid-utf8":
        sys.stdout.buffer.write(b"\xff\xfeinvalid stdout\n")
        sys.stdout.buffer.flush()
        sys.stderr.buffer.write(b"\x80\x81invalid stderr\n")
        sys.stderr.buffer.flush()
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
    elif mode == "input-mismatch":
        unrelated = input_path.with_name(f"unrelated-copy-{input_path.name}")
        unrelated.write_bytes(source)
        success["input"] = str(unrelated)
    elif mode == "command-mismatch":
        success["command"] = "validate"
    elif mode == "type-mismatch":
        success["type"] = "workflow" if diagram_type != "workflow" else "architecture"
    elif mode == "mutate-source":
        input_path.write_text('{"mutated":true}\n', encoding="utf-8")
    receipt_path = (
        output_path.with_suffix(".receipt.json")
        if output_path.suffix
        else Path(f"{output_path}.receipt.json")
    )
    sidecar = json.loads(json.dumps(success))
    if mode == "sidecar-mismatch":
        sidecar["output"] = str(output_path.with_name("different.html"))
    if mode == "sidecar-not-regular":
        receipt_path.mkdir()
    elif mode != "missing-sidecar":
        encoded_sidecar = json.dumps(sidecar, ensure_ascii=False) + "\n"
        if mode == "oversized-sidecar":
            encoded_sidecar += " " * (2 * 1024 * 1024)
        receipt_path.write_text(encoded_sidecar, encoding="utf-8")
    if mode == "exit-failure-success-receipt":
        return emit(success, mode=mode, exit_code=1)
    return emit(success, mode=mode, exit_code=0)


def export_command(args: list[str], mode: str) -> int:
    artifact_path = Path(args[0]).resolve()
    svg_path = Path(option(args, "--svg", "")).resolve()
    png_path = Path(option(args, "--png", "")).resolve()
    theme = option(args, "--theme", "dark")
    failed = failure("export", None, "fake export failed")
    failed.update({"status": "fail", "stage": "export", "outputs": {}})
    if mode == "valid-failure":
        return emit(failed, mode=mode, exit_code=1)
    artifact = artifact_path.read_bytes()
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="16"><text x="1" y="12">fake</text></svg>\n'
    png = ONE_PIXEL_PNG
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    if mode == "partial-output-failure":
        svg_path.write_bytes(svg)
        return emit(failed, mode=mode, exit_code=1)
    if mode == "partial-pair-failure":
        svg_path.write_bytes(svg)
        png_path.write_bytes(png)
        return emit(failed, mode=mode, exit_code=1)
    if mode == "cleanup-blocked":
        svg_path.mkdir()
        png_path.write_bytes(png)
        return emit(failed, mode=mode, exit_code=1)
    if mode == "malformed-svg-root":
        svg = b"<html><body>not svg</body></html>\n"
    elif mode == "malformed-svg-end":
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><path/></svx>\n'
    elif mode == "malformed-png-ihdr":
        png = b"\x89PNG\r\n\x1a\nFAKE"
    elif mode == "malformed-png-iend":
        png = png[:-12]
    svg_path.write_bytes(svg)
    png_path.write_bytes(png)
    success: dict[str, Any] = {
        "schemaVersion": 1,
        "ok": True,
        "command": "export",
        "status": "pass",
        "theme": theme,
        "artifact": {"path": str(artifact_path), "sha256": sha256(artifact), "bytes": len(artifact)},
        "inputUnchanged": True,
        "outputs": {
            "svg": {"path": str(svg_path), "bytes": len(svg), "sha256": sha256(svg)},
            "png": {"path": str(png_path), "bytes": len(png), "sha256": sha256(png)},
        },
        "chrome": {"status": "available", "executable": "fake-chrome"},
        "observedTempRoot": os.environ.get("ARCHIFY_TMPDIR"),
    }
    if mode == "identity-mismatch":
        success["outputs"]["png"]["sha256"] = "0" * 64
    elif mode == "output-mismatch":
        success["outputs"]["svg"]["path"] = str(svg_path.with_name("other.svg"))
    elif mode == "mutate-source":
        artifact_path.write_text("mutated by fake export\n", encoding="utf-8")
    elif mode == "command-mismatch":
        success["command"] = "deliver"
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
            image_bytes = ONE_PIXEL_PNG
            image.write_bytes(image_bytes)
            screenshots.append(
                {
                    "width": width,
                    "height": height,
                    "theme": theme,
                    "ok": True,
                    "overflowX": False,
                    "overflowY": False,
                    "file": image.name,
                    "bytes": len(image_bytes),
                    "sha256": sha256(image_bytes),
                }
            )
    contact_bytes = contact.read_bytes()
    receipt["captures"] = {
        "status": "pass",
        "screenshots": screenshots,
        "contactSheet": contact.name,
        "contactSheetEvidence": {
            "file": contact.name,
            "bytes": len(contact_bytes),
            "sha256": sha256(contact_bytes),
        },
    }
    if mode == "capture-identity-mismatch":
        receipt["captures"]["screenshots"][0]["sha256"] = "0" * 64
    elif mode == "contact-identity-mismatch":
        receipt["captures"]["contactSheetEvidence"]["sha256"] = "0" * 64
    elif mode == "capture-bool-bytes":
        receipt["captures"]["screenshots"][0]["bytes"] = True
    elif mode == "capture-missing":
        receipt["captures"]["screenshots"].pop()
    elif mode == "capture-duplicate":
        receipt["captures"]["screenshots"][-1].update(
            {
                "width": receipt["captures"]["screenshots"][0]["width"],
                "height": receipt["captures"]["screenshots"][0]["height"],
                "theme": receipt["captures"]["screenshots"][0]["theme"],
            }
        )
    elif mode == "capture-wrong-size":
        receipt["captures"]["screenshots"][0]["width"] = 1439
    elif mode == "capture-wrong-theme":
        receipt["captures"]["screenshots"][0]["theme"] = "sepia"
    elif mode == "capture-wrong-extension":
        screenshot = output_path.parent / receipt["captures"]["screenshots"][0]["file"]
        renamed = screenshot.with_suffix(".jpg")
        os.replace(screenshot, renamed)
        receipt["captures"]["screenshots"][0]["file"] = renamed.name
    elif mode == "capture-invalid-png":
        screenshot = output_path.parent / receipt["captures"]["screenshots"][0]["file"]
        invalid = b"not a png\n"
        screenshot.write_bytes(invalid)
        receipt["captures"]["screenshots"][0]["bytes"] = len(invalid)
        receipt["captures"]["screenshots"][0]["sha256"] = sha256(invalid)
    elif mode == "contact-wrong-extension":
        renamed = contact.with_suffix(".txt")
        os.replace(contact, renamed)
        contact = renamed
        receipt["captures"]["contactSheet"] = contact.name
        receipt["captures"]["contactSheetEvidence"]["file"] = contact.name
    receipt["sidecars"] = {"receipt": receipt_path.name, "contactSheet": contact.name}
    if mode == "missing-sidecar":
        contact.unlink()
    elif mode == "escaping-sidecar":
        receipt["sidecars"]["receipt"] = "../outside-visual-receipt.json"
    sidecar_receipt = json.loads(json.dumps(receipt))
    if mode == "receipt-mismatch":
        sidecar_receipt["visualReview"] = "complete"
    if mode == "visual-receipt-not-regular":
        receipt_path.mkdir()
    else:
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
    delivery_receipt_path = (
        output_path.with_suffix(".receipt.json")
        if output_path.suffix
        else Path(f"{output_path}.receipt.json")
    )
    delivery_receipt = json.loads(delivery_receipt_path.read_text(encoding="utf-8"))
    validation = delivery_receipt.get("validation", {})
    inventory = bound_inventory(delivery_receipt)
    success: dict[str, Any] = {
        "schemaVersion": 1,
        "ok": True,
        "command": "visual-check",
        "status": "pass",
        "visualReview": "pending",
        "artifact": {"path": str(output_path), "sha256": sha256(artifact), "bytes": len(artifact)},
        "state": {"detail": "read", "motion": "still"},
        "chrome": {"status": "available", "executable": "fake-chrome"},
        "containment": {
            "status": "pass",
            "viewports": [
                {
                    "width": width,
                    "height": height,
                    "theme": "light",
                    "innerWidth": width,
                    "innerHeight": height,
                    "scrollWidth": width,
                    "scrollHeight": height,
                    "overflowX": False,
                    "overflowY": False,
                    "ok": True,
                    "resolvedTheme": "light",
                }
                for width, height in (
                    (1440, 900),
                    (1600, 1000),
                    (1920, 1080),
                    (2048, 1320),
                )
            ],
        },
        "artifactChecks": {
            "status": "bound-pass",
            "source": delivery_receipt_path.name,
            "validation": {
                "checksPassed": validation.get("checksPassed", len(CHECKS)),
                "checkCount": validation.get("checkCount", len(CHECKS)),
                "compositionStatus": validation.get("compositionStatus", "pass"),
            },
            "inventory": inventory,
        },
        "objectiveChecks": {
            "status": "pass",
            "thresholds": {"minimumFontSizePx": 8, "minimumCanvasUtilization": 0.08},
            "checks": [
                {
                    "id": check_id,
                    "status": "pass",
                    "observed": (
                        {
                            "mismatchedViewports": 0,
                            "expectedNodes": inventory["nodeCount"],
                            "expectedEdges": inventory["edgeCount"],
                            "expectedCriticalLabels": inventory["criticalLabelCount"],
                        }
                        if check_id == "semantic-inventory"
                        else {}
                    ),
                }
                for check_id in OBJECTIVE_CHECKS
            ],
        },
        "diagnostics": [],
        "diagnosticCount": 0,
        "diagnosticsTruncated": False,
    }
    if mode == "objective-mismatch":
        success["objectiveChecks"]["status"] = "fail"
        success["objectiveChecks"]["checks"][0]["status"] = "fail"
    elif mode == "artifact-checks-unavailable":
        success["artifactChecks"] = {"status": "unavailable", "source": None}
    elif mode == "artifact-checks-ignored":
        success["artifactChecks"] = {
            "status": "ignored",
            "source": delivery_receipt_path.name,
            "reason": "validation-envelope-unavailable",
        }
    elif mode == "semantic-inventory-missing":
        success["objectiveChecks"]["checks"] = [
            item
            for item in success["objectiveChecks"]["checks"]
            if item.get("id") != "semantic-inventory"
        ]
    elif mode == "artifact-checks-source-mismatch":
        success["artifactChecks"]["source"] = "different.receipt.json"
    elif mode == "artifact-checks-validation-mismatch":
        success["artifactChecks"]["validation"]["checksPassed"] -= 1
    elif mode == "artifact-checks-inventory-mismatch":
        success["artifactChecks"]["inventory"]["nodeCount"] += 1
    elif mode == "artifact-checks-fingerprint-mismatch":
        success["artifactChecks"]["inventory"]["nodeFingerprint"] = "0" * 64
    elif mode == "semantic-observed-mismatch":
        success["objectiveChecks"]["checks"][0]["observed"]["expectedNodes"] += 1
    elif mode == "containment-empty":
        success["containment"]["viewports"] = []
    elif mode == "containment-missing":
        success["containment"]["viewports"].pop()
    elif mode == "containment-duplicate":
        success["containment"]["viewports"][-1] = dict(success["containment"]["viewports"][0])
    elif mode == "containment-wrong-size":
        success["containment"]["viewports"][0]["width"] = 1439
    elif mode == "containment-wrong-theme":
        success["containment"]["viewports"][0]["theme"] = "dark"
    elif mode == "containment-bool-width":
        success["containment"]["viewports"][0]["width"] = True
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
    if command == "export":
        return export_command(args[1:], mode)
    if command == "visual-check":
        return visual_check_command(args[1:], mode)
    if command == "compare":
        return compare_command(args[1:], mode)
    print(f"Unsupported fake command: {command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
