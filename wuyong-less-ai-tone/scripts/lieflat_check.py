#!/usr/bin/env python3
"""Bounded, read-only observations from a verified offline lieflat detector."""
from __future__ import annotations

import argparse
import hashlib
import importlib.machinery
import json
import os
from pathlib import Path
import re
import sys
import types

sys.dont_write_bytecode = True
import natural_prose as prose


ROOT = Path(__file__).absolute().parent.parent
VENDOR_RELATIVE = "scripts/vendor/lieflat-less-ai-tone/detect.py"
MAX_BYTES = 512 * 1024
MAX_ITEMS = 100
MAX_EXCERPT = 240
GROUPS = ("rename", "cohesion", "colon", "iso3")


def _regular_file(path: Path) -> Path:
    """Reject links, junctions, directories and special files before opening."""
    path = Path(os.path.abspath(path))
    for node in (path, *path.parents):
        if node.is_symlink() or (hasattr(node, "is_junction") and node.is_junction()):
            raise ValueError("symbolic links and junctions are not supported")
    if not path.is_file():
        raise ValueError("input must be one regular file, not a directory or special file")
    return path


def _read(path: str) -> str:
    if path != "-":
        _regular_file(Path(path))
    return prose._read(path)


def _load_detector() -> tuple[types.ModuleType, dict]:
    lock_path = _regular_file(ROOT / "upstream.lock.json")
    with lock_path.open("rb") as stream:
        lock_bytes = stream.read(64 * 1024 + 1)
    if len(lock_bytes) > 64 * 1024:
        raise ValueError("upstream lock exceeds its 64 KiB budget")
    lock = json.loads(lock_bytes.decode("utf-8"))
    if lock.get("schema_version") != "wuyong-less-ai-tone-upstream/v1":
        raise ValueError("unsupported upstream lock schema")
    if lock.get("digest_policy") != "lf-normalized-utf8":
        raise ValueError("unsupported upstream digest policy")
    upstream = lock.get("upstream")
    if not isinstance(upstream, dict) or not all(
        isinstance(upstream.get(field), str) and upstream[field]
        for field in ("name", "url", "commit", "license", "copyright")
    ):
        raise ValueError("upstream provenance is incomplete")
    if not re.fullmatch(r"[0-9a-f]{40}", upstream["commit"]):
        raise ValueError("upstream commit must be a full lowercase Git revision")
    entries = [entry for entry in lock.get("files", [])
               if isinstance(entry, dict) and entry.get("path") == VENDOR_RELATIVE]
    if len(entries) != 1 or not re.fullmatch(r"[0-9a-f]{64}", str(entries[0].get("sha256", ""))):
        raise ValueError("lock must pin exactly one detector digest")
    if entries[0].get("source") != "scripts/detect.py":
        raise ValueError("unexpected upstream detector source identity")
    path = _regular_file(ROOT / VENDOR_RELATIVE)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("upstream detector exceeds its source budget")
    loader = importlib.machinery.SourceFileLoader("less_ai_tone_pinned_lieflat", str(path))
    source = loader.get_source(loader.name)
    if source is None:
        raise ValueError("upstream detector source is unavailable")
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    if digest != entries[0]["sha256"]:
        raise ValueError("upstream detector digest mismatch; execution refused")
    module = types.ModuleType(loader.name)
    module.__file__ = str(path)
    # Execute exactly the verified source; never re-read source/bytecode after hashing.
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module, {**upstream, "detector_sha256": digest, "digest_policy": lock["digest_policy"]}


def _masked(text: str) -> tuple[str, dict]:
    warnings = prose._format_warnings(text)
    ranges = prose._merge(
        prose._literal_ranges(text) + prose._anchors(text)
        + [(warning["start"], len(text)) for warning in warnings]
    )
    characters = list(text)
    for start, end in ranges:
        characters[start:end] = [char if char in "\r\n" else " " for char in text[start:end]]
    return "".join(characters), {
        "protected_characters": sum(end - start for start, end in ranges),
        "format_warnings": warnings,
        "offset_policy": "original Unicode character positions and line endings retained",
        "semantic_facts": "unverified; only literal regions and lexical anchors are masked",
    }


def _metrics(result: dict) -> dict:
    return {key: result[key] for key in ("meta", "density", "char_density", "structure")}


def _applicability(text: str) -> dict:
    hanzi = len(re.findall(r"[一-鿿]", text))
    return {
        "status": "not_applicable" if not hanzi else "partial" if hanzi < 500 else "applicable",
        "hanzi": hanzi,
        "minimum_hanzi_reference": 500,
        "scope": "Chinese prose heuristics; English prose and authorship are not evaluated",
    }


def _base(text: str, source: dict, protection: dict) -> dict:
    return {
        "schema_version": "lieflat-prose-observations/v1",
        "status": "ok", "source": source,
        "input_sha256": prose._digest(text),
        "protection": protection,
        "authorship_detection": False,
        "writing_quality": "unverified", "semantic_judgment": "unverified",
        "diagnostic_only": True,
        "limits": {"input_bytes": MAX_BYTES, "shown_items": MAX_ITEMS, "excerpt_characters": MAX_EXCERPT},
        "interpretation": "Observations are not rewrite instructions, quality proof or an acceptance gate.",
    }


def check(text: str) -> dict:
    prose._validate_text(text)
    detector, source = _load_detector()
    masked, protection = _masked(text)
    raw = detector.measure_docs([("input", text)])
    eligible = detector.measure_docs([("input", masked)])
    levels = {name: level for level, name, *_rest in detector.REGEX_HITS}
    observations = []
    total = sum(len(values) for values in eligible["hits"].values()) + len(eligible["syn_hits"])
    for rule, values in eligible["hits"].items():
        for hit in values[:max(0, MAX_ITEMS - len(observations))]:
            observations.append({
                "rule": rule, "upstream_level": levels[rule], "line": hit["line"],
                "excerpt": hit["excerpt"][:MAX_EXCERPT],
                "review_policy": "report_only" if levels[rule] in {"H", "X"} else "context_required",
            })
    for hit in eligible["syn_hits"][:max(0, MAX_ITEMS - len(observations))]:
        observations.append({"rule": "synonym_rotation_heuristic", "line": hit["line"],
                             "excerpt": hit["excerpt"][:MAX_EXCERPT], "review_policy": "context_required"})
    result = _base(text, source, protection)
    result.update({
        "operation": "check", "applicability": _applicability(masked),
        "raw_statistics": {"scope": "unmasked source; includes protected content", "metrics": _metrics(raw),
                           "rule_counts": {key: len(values) for key, values in raw["hits"].items()}},
        "masked_statistics": {"scope": "eligible prose after local literal/fact/status masking", "metrics": _metrics(eligible),
                              "rule_counts": {key: len(values) for key, values in eligible["hits"].items()}},
        "observations": observations, "shown": len(observations), "total": total,
        "truncated": total > len(observations),
    })
    return result


def candidates(text: str) -> dict:
    prose._validate_text(text)
    detector, source = _load_detector()
    masked, protection = _masked(text)
    extracted = detector.extract_candidates([("input", masked)])
    # Share the display budget across all available groups before extending one.
    # A prolific rename group must not hide the entire colon/iso3 branch.
    quotas = {group: 0 for group in GROUPS}
    for _ in range(MAX_ITEMS):
        available = [group for group in GROUPS if quotas[group] < len(extracted[group])]
        if not available:
            break
        group = min(available, key=lambda key: quotas[key])
        quotas[group] += 1
    shown = 0
    groups = {}
    for group in GROUPS:
        upstream_items = extracted[group]
        items = upstream_items[:quotas[group]]
        shown += len(items)
        converted = []
        for item in items:
            clipped = dict(item)
            truncated_fields = []
            for key, value in item.items():
                if isinstance(value, str) and len(value) > MAX_EXCERPT:
                    clipped[key] = value[:MAX_EXCERPT]
                    truncated_fields.append(key)
                elif isinstance(value, list):
                    clipped[key] = [entry[:MAX_EXCERPT] if isinstance(entry, str) else entry for entry in value]
                    if any(isinstance(entry, str) and len(entry) > MAX_EXCERPT for entry in value):
                        truncated_fields.append(key)
            clipped["text_truncated"] = truncated_fields
            clipped["semantic_judgment"] = "unverified"
            converted.append(clipped)
        total = extracted["meta"][f"n_{group}"]
        groups[group] = {"items": converted, "shown": len(items), "total": total,
                         "upstream_shown": len(upstream_items), "truncated": len(items) < total}
    total = sum(extracted["meta"][f"n_{group}"] for group in GROUPS)
    result = _base(text, source, protection)
    result.update({"operation": "candidates", "applicability": _applicability(masked),
                   "upstream_meta": extracted["meta"], "groups": groups,
                   "shown": shown, "total": total, "truncated": shown < total,
                   "coverage": "candidate extraction only; capped and clipped text is not semantically reviewed"})
    return result


def main(argv: list[str] | None = None) -> int:
    # Pipes on Windows can inherit a legacy code page. Our CLI contract is UTF-8
    # JSON regardless of the host locale; importing the module changes no streams.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("check", "candidates"))
    parser.add_argument("input", help="one UTF-8 file or '-' for stdin")
    args = parser.parse_args(argv)
    try:
        text = _read(args.input)
        result = check(text) if args.operation == "check" else candidates(text)
    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({"status": "error", "diagnostic_only": True, "detail": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0  # Successful scanning, including inapplicability, is never a prose-quality gate.


if __name__ == "__main__":
    raise SystemExit(main())
