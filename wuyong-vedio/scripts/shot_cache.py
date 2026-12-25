"""Read-only, per-position canvas reuse. Never follow paths supplied by old receipts."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import timeline


def cache_key(settings, visual, index, total, count, items, renderer_sha, browser):
    """Hash just the inputs visible to this frame, including global progress UI."""
    data = dict(settings, renderer_sha256=renderer_sha, browser=str(browser),
                scene_index=index, total_scenes=total, frame_count=count, visual=visual)
    if "image_asset_id" in visual:
        data["image_sha256"] = items[visual["image_asset_id"]]["sha256"]
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def previous(root, output):
    if root is None:
        return {}
    root = timeline.safe_path(root)
    if output.is_relative_to(root):
        raise ValueError("Output must be outside the previous run")
    folder = root
    if not timeline.safe_path(root / "receipt.json").is_file():
        folder = timeline.safe_path(root / "stages" / "animation")
    receipt, _ = timeline._load(folder / "receipt.json")
    shots = receipt.get("shots")
    if (receipt.get("status") != "ok" or not isinstance(shots, list)
            or not 1 <= len(shots) <= 30 or not all(isinstance(s, dict) for s in shots)):
        raise ValueError("Invalid animation receipt")
    result = {}
    for index, shot in enumerate(shots):
        if shot.get("kind") == "external_clip":
            continue
        path = timeline.safe_path(folder / f"shot-{index+1:04d}.mp4")
        if (not path.is_file() or shot.get("source") != "local-canvas"
                or timeline._local(shot.get("path")) != path):
            raise ValueError("Missing or unsafe cached canvas shot")
        result[index] = (path, shot)
    return result


def restore(candidate, key, target, canvas, fps, count, index, visual, verify):
    """A mismatch invalidates only one shot. Missing or unsafe cache paths fail closed."""
    if candidate is None:
        return None
    path, shot = candidate
    if shot.get("cache_key") != key or shot.get("frame_count") != count:
        return None
    warnings = shot.get("overflow_warnings")
    if not isinstance(warnings, list) or any(
            not isinstance(w, dict) or set(w) != {"scene_index", "text", "element"}
            or w["scene_index"] != index or not isinstance(w["text"], str)
            or not isinstance(w["element"], str) for w in warnings):
        return None
    if visual["kind"] == "product_showcase" and (
            shot.get("frame_style") not in ("glass_card", "seamless_dark")
            or shot.get("image_asset_id") != visual["image_asset_id"]):
        return None
    try:
        digest = verify(path, canvas, fps, count)
    except (ValueError, subprocess.SubprocessError, KeyError, StopIteration, ZeroDivisionError):
        return None
    if digest != shot.get("sha256"):
        return None
    shutil.copyfile(path, target)
    if timeline.sha256(target) != digest:
        raise ValueError("Cached shot changed during copy")
    return shot
