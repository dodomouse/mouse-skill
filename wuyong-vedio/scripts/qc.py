"""Measure the encoded programme. Black and static pictures are observations only."""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

import timeline


def _run(video, *args):
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-n", "-xerror",
         "-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,avi",
         "-i", timeline.safe_path(video), *args],
        check=True, capture_output=True, timeout=1200)


def _metrics(video, pictures=False):
    filters = ["-map", "0:a:0", "-af", "ebur128=peak=true:framelog=verbose"]
    if pictures:
        filters += ["-map", "0:v:0", "-vf", "blackdetect=d=0.15,freezedetect=d=0.5"]
    log = _run(video, *filters, "-f", "null", "-").stderr.decode("utf-8", "replace")
    summary = log.rsplit("Summary:", 1)[-1]
    result = {}
    for key, label in (("integrated_lufs", "I"), ("true_peak_dbtp", "Peak"), ("lra", "LRA")):
        match = re.search(rf"^\s*{label}:\s*(-?[\d.]+|-inf)\s", summary, re.M)
        if not match:
            raise ValueError("Missing ebur128 measurement: " + label)
        result[key] = None if match[1] == "-inf" else float(match[1])
    return result, log


def _intervals(log, kind, duration):
    rows = []
    start = None
    for action, value in re.findall(rf"{kind}_(start|end):\s*([-+0-9.eE]+)", log):
        if action == "start":
            start = float(value)
        elif start is not None:
            rows.append(dict(start=start, end=float(value)))
            start = None
    if start is not None:
        rows.append(dict(start=start, end=duration))
    return rows


def _sheet(video, scenes, folder):
    # Frame indices are valid for both CFR and VFR. Two narration windows
    # may share a frame, so retain duplicates when laying out the mosaic.
    indices = [(s["start_frame"] + s["end_frame"]) // 2 for s in scenes]
    if not 1 <= len(indices) <= 100 or any(type(i) is not int or not 0 <= i < timeline.MAX_FRAMES
                                          for i in indices):
        raise ValueError("Invalid contact sheet indices")
    unique = sorted(set(indices))
    select = "+".join(rf"eq(n\,{i})" for i in unique)
    w, h = 320, 180
    chain = (f"select={select},scale={w}:{h}:force_original_aspect_ratio=decrease,"
             f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1")
    frames = _run(video, "-map", "0:v:0", "-vf", chain, "-fps_mode", "passthrough",
                  "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1").stdout
    stride = w*h*3
    if len(frames) != stride*len(unique):
        raise ValueError("Missing scene midpoint")
    cells = {n: frames[i*stride:(i+1)*stride] for i, n in enumerate(unique)}
    cols = math.ceil(math.sqrt(len(indices)))
    rows = math.ceil(len(indices)/cols)
    mosaic = subprocess.run(
        ["ffmpeg", "-hide_banner", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{w}x{h}", "-i", "pipe:0", "-vf", f"tile={cols}x{rows}:padding=2:margin=2",
         "-frames:v", "1", "-c:v", "mjpeg", "-q:v", "3", "-f", "image2pipe", "pipe:1"],
        input=b"".join(cells[i] for i in indices), stdout=subprocess.PIPE, check=True, timeout=90).stdout
    if not mosaic.startswith(b"\xff\xd8"):
        raise ValueError("Contact sheet encoding failed")
    target = timeline.safe_path(folder / "contact_sheet.jpg")
    with target.open("xb") as fp:
        fp.write(mosaic)
    return str(target), indices


def inspect_delivery(video_path, timeline_plan, out_dir):
    folder = timeline.safe_path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    metrics, log = _metrics(video_path, pictures=True)
    duration = timeline_plan["duration_us"] / timeline.US
    sheet, indices = _sheet(video_path, timeline_plan["scenes"], folder)
    return dict(metrics, black_intervals=_intervals(log, "black", duration),
                freeze_intervals=_intervals(log, "freeze", duration),
                contact_sheet=sheet, midpoint_frames=indices)


def loudnorm_delivery(video_path, output_path, *, target_i=-16.0, target_tp=-1.5, target_lra=11.0) -> dict:
    """Normalize audio in two passes, copy the video, measure the final AAC."""
    source, target = map(timeline.safe_path, (video_path, output_path))
    if target.suffix.lower() != ".mp4":
        raise ValueError("Expected a new MP4 output")
    if target.exists():
        raise FileExistsError(target)
    for value, low, high in ((target_i, -70, -5), (target_tp, -9, 0), (target_lra, 1, 50)):
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError("Invalid loudnorm target")
    params = f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}"
    log = _run(source, "-map", "0:a:0", "-af", params+":print_format=json",
               "-f", "null", "-").stderr.decode("utf-8", "replace")
    blocks = re.findall(r'\{\s*"input_i"[^{}]*\}', log)
    if not blocks:
        raise ValueError("Missing loudnorm first pass")
    data = json.loads(blocks[-1])
    names = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    i, tp, lra, threshold, offset = [float(data[k]) for k in names]
    if not all(map(math.isfinite, (i, tp, lra, threshold, offset))):
        raise ValueError("Cannot normalize silent or unmeasurable audio")
    measured = (f":measured_I={i}:measured_TP={tp}:measured_LRA={lra}:measured_thresh={threshold}"
                f":offset={offset}:linear=true")
    ceiling = min(0.98, 10 ** ((target_tp - 0.45) / 20))
    chain = f"{params}{measured},aresample=48000,alimiter=limit={ceiling:.6f}:level=false:asc=false:attack=1:release=25"
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        file = Path(tmp) / "normalized.mp4"
        _run(source, "-map", "0:v:0", "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
             "-c:v", "copy", "-af", chain, "-ar", "48000", "-c:a", "aac",
             "-b:a", "160k", "-movflags", "+faststart", file)
        after, _ = _metrics(file)
        digest = timeline.sha256(file)
        os.link(file, target)
    # Short, transient-heavy clips can hit the peak ceiling before reaching
    # target I. Report that constraint instead of claiming a compliant export.
    deviations = []
    if abs(after["integrated_lufs"] - target_i) > .5:
        deviations.append("integrated_lufs")
    if after["true_peak_dbtp"] is None or after["true_peak_dbtp"] > target_tp:
        deviations.append("true_peak_dbtp")
    if after["lra"] > target_lra:
        deviations.append("lra")
    return dict(schema_version=1, status="partial" if deviations else "ok", deviations=deviations,
                output=str(target), sha256=digest,
                targets=dict(integrated_lufs=target_i, true_peak_dbtp=target_tp, lra=target_lra),
                before=dict(integrated_lufs=i, true_peak_dbtp=tp, lra=lra), after=after,
                before_lufs=i, after_lufs=after["integrated_lufs"])


def extract_cover(video_path, output_path, *, frame_index: int) -> dict:
    """Extract one deterministic settled frame as a PNG or JPEG cover image."""
    source, target = map(timeline.safe_path, (video_path, output_path))
    ext = target.suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg"):
        raise ValueError("Cover output must end with .png, .jpg or .jpeg")
    if target.exists():
        raise FileExistsError(target)
    if type(frame_index) is not int or not 0 <= frame_index < timeline.MAX_FRAMES:
        raise ValueError("Invalid cover frame index")
    codec, magic = ("png", b"\x89PNG\r\n\x1a\n") if ext == ".png" else ("mjpeg", b"\xff\xd8")
    frame = _run(source, "-map", "0:v:0", "-vf", rf"select=eq(n\,{frame_index})",
                 "-frames:v", "1", "-f", "image2pipe", "-c:v", codec, "pipe:1").stdout
    if not frame.startswith(magic):
        raise ValueError("Cover frame extraction failed")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as fp:
        fp.write(frame)
    return dict(path=str(target), sha256=timeline.sha256(target), frame_index=frame_index)
