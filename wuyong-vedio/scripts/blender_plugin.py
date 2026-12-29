"""Optional external Blender worker. Only packaged templates can be executed."""
from collections import Counter
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import time

import model_guard
import timeline


TEMPLATES = Path(__file__).resolve().with_name("blender_templates")
SHOTS = ("product_turntable", "architecture_nodes", "data_bars_3d")
ENGINES = ("cycles_cpu", "cycles_metal", "eevee")
MAX_SECONDS = 1800


class RenderError(ValueError):
    """An engine error that may permit an explicitly requested CPU retry."""


def _binary():
    configured = os.environ.get("WUYONG_BLENDER_BIN")
    candidates = [configured] if configured else [
        shutil.which("blender"), "/Applications/Blender.app/Contents/MacOS/Blender"]
    for name in candidates:
        if not name:
            continue
        path = Path(name)
        if (path.is_absolute() and ".." not in path.parts and path.is_file()
                and not path.is_symlink() and path.resolve() == path and os.access(path, os.X_OK)):
            return path
    return None


def _environment(root):
    env = {key: str(root) for key in ("HOME", "TMP", "TMPDIR", "TEMP", "USERPROFILE",
                                       "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "APPDATA", "LOCALAPPDATA")}
    env.update(PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1", LANG="en_US.UTF-8",
               PATH=os.defpath, BLENDER_USER_CONFIG=str(root/"config"),
               BLENDER_USER_SCRIPTS=str(root/"scripts"), BLENDER_USER_EXTENSIONS=str(root/"extensions"))
    if os.name == "nt":
        env["SystemRoot"] = os.environ["SystemRoot"]
    return env


def _invoke(binary, name, params, work, timeout):
    if name not in (*SHOTS, "capability_probe"):
        raise ValueError("Unknown Blender template")
    script = TEMPLATES / (name + ".py")
    if (TEMPLATES.is_symlink() or not script.is_file() or script.is_symlink()
            or (TEMPLATES / "stage.py").is_symlink()):
        raise ValueError("Missing or linked Blender template")
    if name == "capability_probe":
        work.mkdir()
    frames = work / "frames"
    frames.mkdir()
    request = work / "params.json"
    timeline._write(request, params)
    argv = [str(binary), "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code",
            "1", "--python", str(script), "--", str(request), str(frames)]
    try:
        # Never reflect raw Blender messages in receipts. Keep stdout off the terminal.
        with tempfile.TemporaryFile(dir=work) as log:
            result = subprocess.run(argv, cwd=work, env=_environment(work), stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT, timeout=timeout)
            if result.returncode != 0:
                raise RenderError("blender_process_failed")
            log.seek(max(0, log.tell()-65536))
            markers = re.findall(rb"(?m)^WUYONG_ENGINE=([a-z_]+)\r?$", log.read())
    except subprocess.TimeoutExpired:
        raise RenderError("blender_timeout") from None
    if name in SHOTS and markers != [params["engine"].encode()]:
        raise RenderError("engine_not_verified")
    return frames


def _capabilities(binary, root):
    folder = _invoke(binary, "capability_probe", {}, root / "doctor", 45)
    try:
        info, _ = timeline._load(folder / "capabilities.json")
        engines = info["engines"]
        if (not isinstance(engines, list) or any(e not in ENGINES for e in engines)
                or not isinstance(info["blender_version"], str)
                or not isinstance(info["metal_devices"], list)
                or any(not isinstance(d, str) for d in info["metal_devices"])
                or ("cycles_metal" in engines and not info["metal_devices"])):
            raise ValueError
    except (ValueError, KeyError, OSError):
        raise RenderError("invalid_capability_probe") from None
    mac = platform.system() == "Darwin"
    return dict(blender_version=info["blender_version"], platform=platform.system(),
                architecture=platform.machine(), engines=engines, metal_devices=info["metal_devices"],
                eevee_requires_desktop_check=mac, render_probe="unverified")


def _validate(scene):
    timeline._check("blender_scene", scene)
    if (any(type(scene[k]) is not int for k in ("width", "height", "fps", "frames"))
            or scene["width"] * scene["height"] > 3840 * 2160):
        raise ValueError("Invalid resolution or frame budget")
    if scene["template"] == "architecture_nodes":
        nodes = timeline._by_id(scene["nodes"])
        layers = Counter(n["layer"] for n in nodes.values())
        if any(type(k) is not int for k in layers) or len(layers) < 2 or max(layers.values()) > 4:
            raise ValueError("Expected two to four layers with at most four nodes each")
        for edge in scene["edges"]:
            a, b = edge["from"], edge["to"]
            if a == b or a not in nodes or b not in nodes:
                raise ValueError("Invalid node connection")


def _stage(scene, work):
    params = dict(scene)
    digests = {}
    for key, check in (("model", model_guard.validate_model), ("hdri", model_guard.validate_hdri)):
        if key not in scene:
            continue
        source = timeline._local(scene[key])
        limit = (192 if key == "model" else 128) << 20
        if not source.is_file() or not 0 < source.stat().st_size <= limit:
            raise ValueError("Invalid local model or lighting file")
        dest = work / (key + source.suffix.lower())
        with source.open("rb") as incoming, dest.open("xb") as output:
            shutil.copyfileobj(incoming, output)
        check(dest)
        params[key] = str(dest)
        digests[key] = timeline.sha256(dest)
    if "camera_shake" in scene:
        import camera_shake
        params["shake_offsets"], params["camera_shake"] = camera_shake.sample(
            scene["camera_shake"], scene["frames"], scene["fps"])
        digests["shake_data.py"] = camera_shake.SHA256
    return params, digests


def _check_frames(folder, scene):
    count = scene["frames"]
    names = [f"{i:04d}.png" for i in range(1, count + 1)]
    timeline.safe_path(folder)
    if set(p.name for p in folder.iterdir()) != set(names):
        raise RenderError("missing_or_extra_frames")
    digests = []
    for name in names:
        path = timeline.safe_path(folder / name)
        if not path.is_file() or path.stat().st_size > 64 << 20:
            raise RenderError("invalid_frame_size")
        with path.open("rb") as fp:
            if fp.read(8) != b"\x89PNG\r\n\x1a\n":
                raise RenderError("invalid_png")
        digests.append(timeline.sha256(path))
    sequence = ["-protocol_whitelist", "file", "-f", "image2", "-start_number", "1",
                "-framerate", str(scene["fps"]), "-i", str(folder / "%04d.png")]
    try:
        def read(cmd):
            return subprocess.check_output(cmd, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
        doc = json.loads(read(["ffprobe", "-v", "error", *sequence, "-show_entries",
                               "frame=width,height", "-of", "json"]))
        if doc.get("frames") != [dict(width=scene["width"], height=scene["height"])] * count:
            raise RenderError("frame_dimensions_or_count")
        # Check every frame, including transitions; a solid saturated color is also a failed frame.
        pixels = read(["ffmpeg", "-nostdin", "-v", "error", "-xerror", *sequence, "-vf",
                       "scale=64:64:flags=area", "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    except (subprocess.SubprocessError, json.JSONDecodeError):
        raise RenderError("png_decode_failed") from None
    size = 64*64*3
    if len(pixels) != count*size:
        raise RenderError("incomplete_png_decode")
    for offset in range(0, len(pixels), size):
        frame = pixels[offset:offset+size]
        channels = [frame[c::3] for c in range(3)]
        if max(frame) < 12 or max(max(ch)-min(ch) for ch in channels) < 6:
            raise RenderError("black_or_uniform_frame")
    return digests, sequence


def _render(binary, info, scene, root):
    requested = scene.get("engine", "auto")
    engines = info["engines"]
    preference = (("cycles_metal", "cycles_cpu", "eevee") if info["platform"] == "Darwin"
                  else ("eevee", "cycles_cpu", "cycles_metal"))
    initial = (next((key for key in preference if key in engines), None)
               if requested == "auto" else requested)
    attempts = [initial]
    if scene.get("allow_fallback") and initial != "cycles_cpu" and "cycles_cpu" in engines:
        attempts.append("cycles_cpu")
    deadline = time.monotonic() + MAX_SECONDS
    reason = None
    for i, engine in enumerate(attempts):
        try:
            if engine not in engines:
                raise RenderError("engine_unavailable")
            # Stage only the validated local assets in the directory containing params.json.
            work = root / f"run{i}"
            work.mkdir()
            params, hashes = _stage(scene, work)
            params["engine"] = engine
            remaining = deadline - time.monotonic()
            if remaining < 1:
                raise RenderError("blender_timeout")
            folder = _invoke(binary, scene["template"], params, work, min(remaining, 45 + scene["frames"]*45))
            digests, sequence = _check_frames(folder, scene)
            record = dict(requested_engine=requested, actual_engine=engine, fallback_used=bool(i),
                          fallback_reason=reason, frame_sha256=digests, input_sha256=hashes)
            if "camera_shake" in params:
                record["camera_shake"] = params["camera_shake"]
            return folder, sequence, record
        except RenderError as exc:
            if i + 1 == len(attempts):
                raise
            reason = str(exc)


def _publish(args, folder, sequence, record, scene, source, info, items):
    video = folder.parent / "shot.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-n", "-v", "error", "-xerror", *sequence,
                    "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", "-an", video], check=True, timeout=300)
    digest = timeline.sha256(video)
    _, size, rate, pts, _ = timeline._video(video, digest)
    if (size != dict(width=scene["width"], height=scene["height"]) or rate != scene["fps"]
            or len(pts) != scene["frames"] or any(t*rate != i for i, t in enumerate(pts))):
        raise ValueError("Encoded 3D shot timing mismatch")
    out = timeline.safe_path(args.out_dir)
    name = out.relative_to(Path.cwd())
    count = scene["frames"]
    stills = [(name / "frames" / f"{i:04d}.png").as_posix() for i in (1, (count+1)//2, count)]
    item = dict(id=args.id, kind="video", source="local-blender", rights_status="verified",
                path=(name / "shot.mp4").as_posix(), sha256=digest)
    ledger = dict(schema_version=1, items=items+[item])
    timeline._check("assets", ledger)
    timeline._by_id(ledger["items"])
    receipt = dict(record, schema_version=1, status="ok", template=scene["template"],
                   scene=source, blender_version=info["blender_version"], width=scene["width"],
                   height=scene["height"], fps=rate.numerator, frame_count=count, stills=stills,
                   video=item["path"], sha256=digest, assets=(name / "assets.json").as_posix(),
                   rights_confirmed=args.rights_confirmed, visual_review="unverified")
    out.mkdir(parents=True, exist_ok=False)
    (out / "frames").mkdir()
    for i in range(1, count+1):
        path = folder / f"{i:04d}.png"
        os.link(path, out / "frames" / path.name)
    os.link(video, out / "shot.mp4")
    timeline._write(out / "assets.json", ledger)
    timeline._write(out / "receipt.json", receipt)
    return {k: v for k, v in receipt.items() if k != "frame_sha256"}


def _base(args):
    out = timeline.safe_path(args.out_dir)
    if out.exists():
        raise ValueError("Choose a new directory for the 3D shot")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", args.id):
        raise ValueError("Invalid 3D asset ID")
    if not args.base_assets:
        return []
    base, _ = timeline._load(args.base_assets)
    timeline._check("assets", base)
    if args.id in timeline._by_id(base["items"]):
        raise ValueError("3D asset ID already in use")
    for row in base["items"]:
        if timeline.sha256(timeline._local(row["path"])) != row["sha256"]:
            raise ValueError("Base asset digest mismatch")
        timeline._check_rights(row)
    return base["items"]


def execute(args, configure):
    binary = _binary()
    if not binary:
        return dict(status="unavailable", reason="blender_not_found")
    doctor = args.action == "blender-doctor"
    if not doctor:
        scene, source = timeline._load(args.scene)
        _validate(scene)
        if ("model" in scene or "hdri" in scene) and not args.rights_confirmed:
            raise ValueError("Confirm usage rights for model and lighting before registration")
        items = _base(args)
    try:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            root = Path(tmp)
            info = _capabilities(binary, root)
            if doctor and not args.probe_render:
                return dict(status="ok", **info)
            try:
                configure()
            except SystemExit:
                return dict(status="unavailable", reason="ffmpeg_or_ffprobe_not_found")
            if doctor:
                scene = dict(schema_version=1, template="product_turntable", width=320, height=180,
                             fps=24, frames=1, engine=args.engine)
                _validate(scene)
            folder, sequence, record = _render(binary, info, scene, root)
            if doctor:
                info.update(record, render_probe="pass")
                return dict(status="ok", **info)
            return _publish(args, folder, sequence, record, scene, source, info, items)
    except RenderError as exc:
        return dict(status="blocked", reason=str(exc))
