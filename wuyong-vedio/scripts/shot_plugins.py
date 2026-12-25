"""Optional external shot plugins (VHS, Manim Community, EffectCraft CLI) and Auto-Editor rough-cut.

Follows blender_plugin.py's isolation model:
- Never executes arbitrary user code, shell commands, or filter expressions from JSON.
- Uses clean temporary HOME/TMPDIR environments without user secrets.
- Verifies output video stream dimensions, monotonic PTS, non-black/non-uniform frames, and SHA-256.
- Publishes shot.mp4 + assets.json + receipt.json into a fresh workspace directory via atomic hardlinks.
"""
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import timeline

MANIM_TEMPLATES = Path(__file__).resolve().with_name("manim_templates")
MANIM_SHOTS = ("formula_steps", "pipeline_flow", "chart_race")
EFFECTCRAFT_PRESETS = ("neon_title", "film_grain_card", "handwritten_callout")
VHS_THEMES = ("Catppuccin Mocha", "Dracula", "GitHub Dark", "TokyoNight")
BIN_ENV = {
    "vhs": ("WUYONG_VHS_BIN", ("vhs",)),
    "manim": ("WUYONG_MANIM_BIN", ("manim",)),
    "effectcraft": ("WUYONG_EFFECTCRAFT_BIN", ("effectcraft-cli",)),
    "auto-editor": ("WUYONG_AUTO_EDITOR_BIN", ("auto-editor",)),
}


class PluginRenderError(ValueError):
    """Controlled external plugin failure mapped to a blocked receipt."""


def _binary(kind):
    env_key, names = BIN_ENV[kind]
    configured = os.environ.get(env_key)
    candidates = [configured] if configured else [shutil.which(n) for n in names]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if (".." in path.parts or not path.is_absolute() or path.is_symlink()
                or not path.is_file() or path.resolve() != path or not os.access(path, os.X_OK)):
            continue
        return path
    return None


def _clean_env(work, *, extra_path_dirs=()):
    env = {key: str(work) for key in ("HOME", "TMP", "TMPDIR", "TEMP", "USERPROFILE",
                                      "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "APPDATA", "LOCALAPPDATA")}
    path_parts = [*extra_path_dirs]
    for tool in ("ffmpeg", "ffprobe"):
        found = shutil.which(tool)
        if found:
            path_parts.append(str(Path(found).resolve().parent))
    path_parts.append(os.defpath)
    env.update(
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
        LANG="en_US.UTF-8",
        DO_NOT_TRACK="1",
        NO_COLOR="0",
        PATH=os.pathsep.join(dict.fromkeys(path_parts)),
    )
    if os.name == "nt" and "SystemRoot" in os.environ:
        env["SystemRoot"] = os.environ["SystemRoot"]
    return env


def _base_assets(out_dir, asset_id, base_assets_path):
    out = timeline.safe_path(out_dir)
    if out.exists():
        raise ValueError("Choose a new output directory for the rendered shot")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", asset_id):
        raise ValueError("Invalid shot asset ID")
    if not base_assets_path:
        return []
    base, _ = timeline._load(base_assets_path)
    timeline._check("assets", base)
    if asset_id in timeline._by_id(base["items"]):
        raise ValueError("Asset ID already exists in base assets")
    for row in base["items"]:
        if timeline.sha256(timeline._local(row["path"])) != row["sha256"]:
            raise ValueError("Base asset digest mismatch")
        timeline._check_rights(row)
    return base["items"]


def _verify_video_frames(video_path, expected_width, expected_height):
    digest = timeline.sha256(video_path)
    info, size, fps, pts, duration = timeline._video(video_path, digest)
    if (size["width"], size["height"]) != (expected_width, expected_height):
        raise PluginRenderError("output_dimensions_mismatch")
    if len(pts) < 1:
        raise PluginRenderError("empty_video_stream")
    indices = sorted({0, len(pts) // 2, len(pts) - 1})
    select_expr = "+".join(f"eq(n\\,{idx})" for idx in indices)
    try:
        pixels = subprocess.check_output(
            ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
             "-i", str(video_path), "-vf", f"select='{select_expr}',scale=64:64:flags=area",
             "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
            stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
        )
    except subprocess.SubprocessError:
        raise PluginRenderError("video_decode_failed") from None
    block = 64 * 64 * 3
    if len(pixels) != len(indices) * block:
        raise PluginRenderError("sample_frame_decode_mismatch")
    for offset in range(0, len(pixels), block):
        frame = pixels[offset:offset + block]
        channels = [frame[c::3] for c in range(3)]
        if max(frame) < 10 or max(max(ch) - min(ch) for ch in channels) < 5:
            raise PluginRenderError("black_or_uniform_frame")
    return digest, info, fps, pts, duration


def _extract_stills(video_path, frame_count, target_dir):
    stills = []
    for label, idx in (("first", 0), ("middle", frame_count // 2), ("last", frame_count - 1)):
        dest = target_dir / f"{label}.png"
        png_bytes = subprocess.check_output(
            ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
             "-i", str(video_path), "-vf", f"select=eq(n\\,{idx})", "-frames:v", "1",
             "-f", "image2pipe", "-c:v", "png", "pipe:1"],
            stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60,
        )
        if not png_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            raise PluginRenderError("still_extraction_failed")
        with dest.open("xb") as fp:
            fp.write(png_bytes)
        stills.append(dest)
    return stills


def _validate_spec(spec, expected_plugin):
    timeline._check("shot_plugin", spec)
    if spec["plugin"] != expected_plugin:
        raise ValueError(f"Expected plugin={expected_plugin}")
    width = spec.get("width", 1280)
    height = spec.get("height", 720)
    fps = spec.get("fps", 30)
    if any(type(v) is not int for v in (width, height, fps)) or width % 2 or height % 2 or width * height > 3840 * 2160:
        raise ValueError("Expected even dimensions up to 3840x2160 and integer fps")
    if expected_plugin == "vhs":
        steps = spec.get("steps")
        if not steps:
            raise ValueError("VHS spec requires non-empty steps")
        for row in steps:
            cmd = row["command"]
            if any(ord(c) < 32 or c in {'"', "\\", "`"} for c in cmd):
                raise ValueError("VHS command display text contains disallowed control/quote characters")
            for line in row.get("output_lines", []):
                if any(ord(c) < 32 for c in line):
                    raise ValueError("VHS output_lines cannot contain control characters")
    elif expected_plugin == "manim":
        tpl = spec.get("template")
        if tpl not in MANIM_SHOTS or not spec.get("title"):
            raise ValueError("Manim spec requires a valid template and title")
        if tpl == "formula_steps" and not spec.get("lines"):
            raise ValueError("formula_steps requires lines")
        if tpl == "pipeline_flow":
            stages = spec.get("stages")
            if not stages:
                raise ValueError("pipeline_flow requires stages")
            timeline._by_id(stages)
        if tpl == "chart_race" and not spec.get("bars"):
            raise ValueError("chart_race requires bars")
    elif expected_plugin == "effectcraft":
        if spec.get("preset") not in EFFECTCRAFT_PRESETS or not spec.get("title"):
            raise ValueError("EffectCraft spec requires preset and title")
    return width, height, fps


def _build_vhs_artifacts(spec, width, height, fps, work):
    """Generate a zero-shell-execution simulated REPL + VHS .tape file."""
    sim_data = work / "repl_steps.json"
    sim_script = work / "repl_sim.py"
    tape_path = work / "demo.tape"
    out_mp4 = work / "shot.mp4"
    prompt = spec.get("prompt", "$ ")
    if any(ord(c) < 32 for c in prompt):
        raise ValueError("Invalid prompt characters")
    steps = spec["steps"]
    timeline._write(sim_data, {"prompt": prompt, "steps": steps})
    sim_script.write_text(
        "import json, sys\n"
        "data = json.loads(open(sys.argv[1], encoding='utf-8').read())\n"
        "prompt = data['prompt']\n"
        "for step in data['steps']:\n"
        "    sys.stdout.write('\\033[1;32m' + prompt + '\\033[0m')\n"
        "    sys.stdout.flush()\n"
        "    _ = sys.stdin.readline()\n"
        "    for line in step.get('output_lines', []):\n"
        "        sys.stdout.write(line + '\\n')\n"
        "    sys.stdout.flush()\n"
        "_ = sys.stdin.readline()\n",
        encoding="utf-8",
    )
    theme = spec.get("theme", "Catppuccin Mocha")
    if theme not in VHS_THEMES:
        raise ValueError("Unsupported VHS theme")
    font_size = spec.get("font_size", 22)
    lines = [
        f'Output "{out_mp4.name}"',
        f"Set Width {width}",
        f"Set Height {height}",
        f"Set Framerate {fps}",
        f"Set FontSize {font_size}",
        f'Set Theme "{theme}"',
        "Set Padding 28",
        "Hide",
        f'Type "{sys.executable} -B repl_sim.py repl_steps.json"',
        "Enter",
        "Sleep 200ms",
        "Show",
    ]
    for step in steps:
        lines.append(f'Type "{step["command"]}"')
        lines.append("Sleep 150ms")
        lines.append("Enter")
        lines.append(f'Sleep {step.get("pause_ms", 600)}ms')
    lines.extend(["Hide", "Enter"])
    tape_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tape_path, out_mp4


def _build_effectcraft_project(spec, width, height, fps, work):
    duration_ms = spec.get("duration_ms", 3000)
    frames = max(1, round(duration_ms * fps / 1000))
    project = {
        "schema_version": 1,
        "compositions": [
            {
                "name": "Main",
                "width": width,
                "height": height,
                "fps": fps,
                "frames": frames,
                "preset": spec["preset"],
                "accent": spec.get("accent", "#45E5C5"),
                "layers": [
                    {"type": "title", "text": spec["title"]},
                    *(
                        [{"type": "subtitle", "text": spec["subtitle"]}]
                        if spec.get("subtitle")
                        else []
                    ),
                ],
            }
        ],
    }
    ecproj = work / "scene.ecproj"
    out_mp4 = work / "shot.mp4"
    timeline._write(ecproj, project)
    return ecproj, out_mp4


def doctor(kind):
    binary = _binary(kind)
    if not binary:
        return {"status": "unavailable", "plugin": kind, "reason": f"{kind}_not_found"}
    try:
        flag = "--version"
        out = subprocess.check_output(
            [str(binary), flag],
            stdin=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=15,
        ).strip()
        first = out.splitlines()[0] if out else "ok"
    except (OSError, subprocess.SubprocessError):
        return {"status": "blocked", "plugin": kind, "binary": str(binary), "reason": f"{kind}_version_probe_failed"}
    return {"status": "ok", "plugin": kind, "binary": str(binary), "version": first[:200]}


def render_shot(kind, spec_path, out_dir, *, asset_id="shot", base_assets=None, configure=None):
    binary = _binary(kind)
    if not binary:
        return {"status": "unavailable", "plugin": kind, "reason": f"{kind}_not_found"}
    spec, spec_ref = timeline._load(spec_path)
    width, height, fps = _validate_spec(spec, kind)
    items = _base_assets(out_dir, asset_id, base_assets)
    if configure:
        try:
            configure()
        except SystemExit:
            return {"status": "unavailable", "plugin": kind, "reason": "ffmpeg_or_ffprobe_not_found"}
    try:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            work = Path(tmp)
            env = _clean_env(work, extra_path_dirs=(str(binary.parent),))
            if kind == "vhs":
                tape_path, raw_mp4 = _build_vhs_artifacts(spec, width, height, fps, work)
                argv = [str(binary), str(tape_path.name)]
            elif kind == "manim":
                tpl = spec["template"]
                script = MANIM_TEMPLATES / f"{tpl}.py"
                if MANIM_TEMPLATES.is_symlink() or not script.is_file() or script.is_symlink():
                    raise ValueError("Missing or linked Manim template")
                params_file = work / "manim_params.json"
                params = dict(spec, width=width, height=height, fps=fps)
                timeline._write(params_file, params)
                env["WUYONG_MANIM_PARAMS"] = str(params_file)
                raw_mp4 = work / "shot.mp4"
                argv = [
                    str(binary), "render", "--format", "mp4", "--media_dir", str(work / "media"),
                    "-o", str(raw_mp4), str(script), "TrustedShot",
                ]
            elif kind == "effectcraft":
                ecproj, raw_mp4 = _build_effectcraft_project(spec, width, height, fps, work)
                argv = [str(binary), "render", "--project", str(ecproj), "--comp", "Main", "--out", str(raw_mp4)]
            else:
                raise ValueError("Unsupported shot plugin")

            with tempfile.TemporaryFile(dir=work) as log:
                proc = subprocess.run(argv, cwd=work, env=env, stdin=subprocess.DEVNULL,
                                      stdout=log, stderr=subprocess.STDOUT, timeout=600)
                if proc.returncode != 0:
                    raise PluginRenderError(f"{kind}_process_failed")
                if kind == "manim":
                    log.seek(max(0, log.tell() - 65536))
                    expected_marker = f"WUYONG_MANIM_TEMPLATE={spec['template']}".encode()
                    if expected_marker not in log.read():
                        raise PluginRenderError("manim_template_marker_missing")
            if not raw_mp4.is_file() or raw_mp4.is_symlink():
                # Manim writes inside media_dir/videos/... when -o is treated as filename
                candidates = [p for p in work.rglob("*.mp4") if p.is_file() and not p.is_symlink()]
                if len(candidates) != 1:
                    raise PluginRenderError(f"{kind}_missing_output_mp4")
                raw_mp4 = candidates[0]

            digest, _, actual_fps, pts, duration = _verify_video_frames(raw_mp4, width, height)
            stills_tmp = work / "stills"
            stills_tmp.mkdir()
            stills = _extract_stills(raw_mp4, len(pts), stills_tmp)

            out = timeline.safe_path(out_dir)
            rel_out = out.relative_to(Path.cwd())
            item = {
                "id": asset_id,
                "kind": "video",
                "source": f"local-{kind}",
                "rights_status": "verified",
                "path": (rel_out / "shot.mp4").as_posix(),
                "sha256": digest,
            }
            ledger = {"schema_version": 1, "items": items + [item]}
            timeline._check("assets", ledger)
            timeline._by_id(ledger["items"])
            receipt = {
                "schema_version": 1,
                "status": "ok",
                "plugin": kind,
                "spec": spec_ref,
                "width": width,
                "height": height,
                "fps": float(actual_fps),
                "frame_count": len(pts),
                "duration_us": round(float(duration) * 1_000_000),
                "video": item["path"],
                "sha256": digest,
                "assets": (rel_out / "assets.json").as_posix(),
                "stills": [(rel_out / "stills" / s.name).as_posix() for s in stills],
                "visual_review": "unverified",
            }
            out.mkdir(parents=True, exist_ok=False)
            (out / "stills").mkdir()
            os.link(raw_mp4, out / "shot.mp4")
            for s in stills:
                os.link(s, out / "stills" / s.name)
            timeline._write(out / "assets.json", ledger)
            timeline._write(out / "receipt.json", receipt)
            return receipt
    except subprocess.TimeoutExpired:
        return {"status": "blocked", "plugin": kind, "reason": f"{kind}_timeout"}
    except PluginRenderError as exc:
        return {"status": "blocked", "plugin": kind, "reason": str(exc)}


def rough_cut(source_video, out_dir, *, asset_id="roughcut", audio_threshold=0.03,
              motion_threshold=0.0, margin_ms=200, base_assets=None, configure=None):
    """Optional pre-analysis silence/motion rough-cut via Auto-Editor with bounded numeric arguments."""
    if (type(audio_threshold) not in (int, float) or isinstance(audio_threshold, bool)
            or not 0.005 <= float(audio_threshold) <= 0.5):
        raise ValueError("audio_threshold must be in [0.005, 0.5]")
    if (type(motion_threshold) not in (int, float) or isinstance(motion_threshold, bool)
            or not 0.0 <= float(motion_threshold) <= 0.5):
        raise ValueError("motion_threshold must be in [0.0, 0.5]")
    if type(margin_ms) is not int or isinstance(margin_ms, bool) or not 0 <= margin_ms <= 2000:
        raise ValueError("margin_ms must be an integer in [0, 2000]")
    src = timeline.safe_path(source_video)
    src_sha = timeline.sha256(src)
    _, src_size, _, src_pts, src_duration = timeline._video(src, src_sha)
    items = _base_assets(out_dir, asset_id, base_assets)

    binary = _binary("auto-editor")
    if not binary:
        return {"status": "unavailable", "plugin": "auto-editor", "reason": "auto-editor_not_found"}
    if configure:
        try:
            configure()
        except SystemExit:
            return {"status": "unavailable", "plugin": "auto-editor", "reason": "ffmpeg_or_ffprobe_not_found"}

    edit_expr = f"audio:{float(audio_threshold):.4f}"
    if float(motion_threshold) > 0:
        edit_expr = f"(or audio:{float(audio_threshold):.4f} motion:{float(motion_threshold):.4f})"
    margin_arg = f"{margin_ms / 1000:.3f}s"

    try:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            work = Path(tmp)
            staged_in = work / ("input" + src.suffix.lower())
            os.link(src, staged_in)
            raw_out = work / "roughcut.mp4"
            argv = [
                str(binary), str(staged_in), "--edit", edit_expr,
                "--margin", margin_arg, "--no-open", "--output-file", str(raw_out),
            ]
            with tempfile.TemporaryFile(dir=work) as log:
                proc = subprocess.run(argv, cwd=work, env=_clean_env(work, extra_path_dirs=(str(binary.parent),)),
                                      stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=600)
                if proc.returncode != 0 or not raw_out.is_file() or raw_out.is_symlink():
                    raise PluginRenderError("auto-editor_process_failed")
            digest, _, out_fps, out_pts, out_duration = _verify_video_frames(
                raw_out, src_size["width"], src_size["height"]
            )
            out = timeline.safe_path(out_dir)
            rel_out = out.relative_to(Path.cwd())
            item = {
                "id": asset_id,
                "kind": "video",
                "source": "local-auto-editor",
                "rights_status": "verified",
                "path": (rel_out / "roughcut.mp4").as_posix(),
                "sha256": digest,
            }
            ledger = {"schema_version": 1, "items": items + [item]}
            timeline._check("assets", ledger)
            timeline._by_id(ledger["items"])
            receipt = {
                "schema_version": 1,
                "status": "ok",
                "plugin": "auto-editor",
                "source_video": src.relative_to(Path.cwd()).as_posix(),
                "source_sha256": src_sha,
                "source_duration_us": round(float(src_duration) * 1_000_000),
                "source_frames": len(src_pts),
                "edit_expression": edit_expr,
                "margin": margin_arg,
                "output_video": item["path"],
                "sha256": digest,
                "output_duration_us": round(float(out_duration) * 1_000_000),
                "output_frames": len(out_pts),
                "fps": float(out_fps),
                "assets": (rel_out / "assets.json").as_posix(),
            }
            out.mkdir(parents=True, exist_ok=False)
            os.link(raw_out, out / "roughcut.mp4")
            timeline._write(out / "assets.json", ledger)
            timeline._write(out / "receipt.json", receipt)
            return receipt
    except subprocess.TimeoutExpired:
        return {"status": "blocked", "plugin": "auto-editor", "reason": "auto-editor_timeout"}
    except PluginRenderError as exc:
        return {"status": "blocked", "plugin": "auto-editor", "reason": str(exc)}
