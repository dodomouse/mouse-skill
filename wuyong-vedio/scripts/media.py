"""Plan local narration, compose with FFmpeg, render trusted HTML/React projects, or invoke isolated shot plugins."""
from array import array
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("MOUSE_MEDIA_HOME", "~/.local/share/mouse-skill/media")).expanduser().resolve()
NODE = HOME / "node"
MODULES = NODE / "node_modules"
ENTRIES = {"hyperframes": "index.html", "remotion": "index.jsx"}
SFX_CHOICES = ("glass_chime", "soft_click", "subtle_riser", "ui_pop", "whoosh_fast", "whoosh_soft")


def run(*command, cwd=None, capture=False):
    return subprocess.run(command, cwd=cwd, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def configure(*, require_node=False):
    os.environ.update(MOUSE_MEDIA_HOME=str(HOME), HYPERFRAMES_NO_TELEMETRY="1", DO_NOT_TRACK="1")
    tools = ("ffmpeg", "ffprobe")
    if (NODE / "package.json").is_file() and shutil.which("node"):
        try:
            binaries = [Path(run("node", "-p", f'require("@{tool}-installer/{tool}").path',
                                 cwd=NODE, capture=True).strip()) for tool in tools]
            if all(path.is_file() and os.access(path, os.X_OK) for path in binaries):
                os.environ["PATH"] = os.pathsep.join([os.environ["PATH"], *(str(p.parent) for p in binaries)])
        except (OSError, subprocess.CalledProcessError):
            if require_node:
                raise
    elif require_node:
        raise SystemExit("Install Node and run python3 external-projects/media.py setup --only video in mouse-skill.")
    missing = [tool for tool in tools if not shutil.which(tool)]
    if missing:
        raise SystemExit(f"Missing {', '.join(missing)} on PATH. Install FFmpeg or use the pinned video runtime.")
    chrome = os.environ.get("HYPERFRAMES_BROWSER_PATH") or shutil.which("google-chrome") or shutil.which("chromium")
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if not chrome and mac.is_file():
        chrome = str(mac)
    if chrome:
        os.environ["HYPERFRAMES_BROWSER_PATH"] = chrome
    return chrome


def init(project, engine, *, blank=False):
    project.mkdir(parents=True, exist_ok=False)
    if engine == "hyperframes":
        shutil.copyfile(MODULES / "gsap/dist/gsap.min.js", project / "gsap.min.js")
    else:
        (project / "node_modules").symlink_to(MODULES, target_is_directory=True)
        shutil.copyfile(NODE / "package.json", project / "package.json")
        (project / ".gitignore").write_text("/node_modules\n")
    if not blank:
        shutil.copyfile(ROOT / "templates" / ENTRIES[engine], project / ENTRIES[engine])


def probe(file):
    data = json.loads(run("ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,width,height,codec_name:format=duration",
                          "-of", "json", file, capture=True))
    duration = float(data["format"]["duration"])
    if not (math.isfinite(duration) and duration > 0 and
            any(s["codec_type"] == "video" for s in data["streams"])):
        raise ValueError("No playable video")
    return data


def _verify_timeline_project_output(project: Path, video_file: Path, info: dict, explicit_audio: bool):
    """Ensure timeline-backed HTML/React renders carry valid canvas, duration, and non-silent audio."""
    tl_file = project / "timeline.json"
    if not tl_file.is_file():
        return None
    if tl_file.is_symlink():
        raise ValueError("Unexpected timeline.json symlink in project")
    plan = json.loads(tl_file.read_text(encoding="utf-8"))
    if not isinstance(plan, dict) or plan.get("schema_version") != 1:
        raise ValueError("Malformed project timeline.json")
    v_stream = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if not v_stream:
        raise ValueError("Missing video stream in rendered project")
    canvas = plan.get("canvas") or {}
    if ("width" in canvas and "height" in canvas
            and (v_stream.get("width"), v_stream.get("height")) != (canvas["width"], canvas["height"])):
        raise ValueError("Rendered project dimensions differ from timeline.json")
    expected_sec = plan.get("duration_us", 0) / 1_000_000
    actual_sec = float(info["format"]["duration"])
    fps = plan.get("fps") or {"num": 30, "den": 1}
    frame_tol = max(0.15, 2.5 * fps["den"] / max(1, fps["num"]))
    if expected_sec > 0 and abs(actual_sec - expected_sec) > frame_tol:
        raise ValueError("Rendered project duration differs from timeline.json")
    if not any(s.get("codec_type") == "audio" for s in info.get("streams", [])):
        raise ValueError("Timeline project rendered without an audio track")
    if not explicit_audio and (project / "media/speech.wav").is_file():
        pcm_bytes = subprocess.check_output(
            ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(video_file),
             "-map", "0:a:0", "-ac", "1", "-ar", "48000", "-f", "s16le", "pipe:1"],
            timeout=120,
        )
        samples = array("h", pcm_bytes)
        if sys.byteorder != "little":
            samples.byteswap()
        if not samples or max(map(abs, samples)) < 16:
            raise ValueError("Timeline project audio track is silent")
        for scene in plan.get("scenes", []):
            s0, s1 = scene.get("start_sample", 0), min(len(samples), scene.get("end_sample", 0))
            if s1 > s0 and max(map(abs, samples[s0:s1])) < 8:
                raise ValueError(f"Timeline project missing active narration in scene {scene.get('id')}")
    return {"timeline_verified": True, "expected_seconds": expected_sec, "actual_seconds": actual_sec}


def render(args, chrome):
    project, out = args.project.resolve(), args.output.absolute()
    engines = [k for k, f in ENTRIES.items() if (project / f).is_file()]
    if len(engines) != 1:
        raise ValueError("Expected exactly one index.html or index.jsx")
    if out.suffix.lower() != ".mp4" or out.exists() or out.is_symlink():
        raise ValueError("Choose a new .mp4 output")
    if args.audio and not args.audio.is_file():
        raise ValueError("Missing narration")
    has_timeline = (project / "timeline.json").is_file()
    builtin_speech = project / "media/speech.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        file = Path(tmp) / "video.mp4"
        if engines[0] == "hyperframes":
            run("node", MODULES / "hyperframes/bin/hyperframes.mjs", "render", ".",
                "--output", file, "--workers", "2", "--no-best-effort", cwd=project)
        else:
            browser = [f"--browser-executable={chrome}"] if chrome else []
            run("node", MODULES / "@remotion/cli/remotion-cli.js", "render", "index.jsx",
                args.composition, file, "--concurrency=2", *browser, cwd=project)
        mux_audio = args.audio.resolve() if args.audio else None
        if not mux_audio and has_timeline and builtin_speech.is_file():
            pre_info = probe(file)
            if not any(x["codec_type"] == "audio" for x in pre_info["streams"]):
                mux_audio = builtin_speech.resolve()
        if mux_audio:
            muxed = Path(tmp) / "narrated.mp4"
            duration = probe(file)["format"]["duration"]
            audio_duration = run("ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "csv=p=0", mux_audio, capture=True)
            audio_seconds, video_seconds = float(audio_duration), float(duration)
            tol = 0.1 if not args.audio and has_timeline else 0.0
            if not (math.isfinite(audio_seconds) and math.isfinite(video_seconds)
                    and 0 < audio_seconds <= video_seconds + tol):
                raise ValueError("Narration must fit the rendered video. Shorten the text or extend the project.")
            run("ffmpeg", "-v", "error", "-i", file, "-i", mux_audio, "-map", "0:v:0",
                "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-shortest", muxed)
            file = muxed
        info = probe(file)
        if args.audio and not any(x["codec_type"] == "audio" for x in info["streams"]):
            raise ValueError("Missing audio stream")
        tl_check = _verify_timeline_project_output(project, file, info, bool(args.audio))
        run("ffmpeg", "-v", "error", "-xerror", "-i", file, "-f", "null", "-")
        os.link(file, out)
        payload = dict(engine=engines[0], output=str(out), **info)
        if tl_check:
            payload.update(tl_check)
        print(json.dumps(payload, ensure_ascii=False))


def layered_doctor():
    """Probe native FFmpeg, external video checkouts, Node packages, and optional shot plugins independently."""
    chrome = None
    ffmpeg_ok = {}
    try:
        chrome = configure(require_node=False)
        for tool in ("ffmpeg", "ffprobe"):
            ffmpeg_ok[tool] = run(tool, "-version", capture=True).splitlines()[0]
        native_status = "ok"
    except (SystemExit, OSError, subprocess.SubprocessError) as exc:
        native_status = f"unavailable: {exc}"

    repos = {}
    for name in ("hyperframes", "remotion", "GPT-code-video-skills"):
        repo_dir = HOME / name
        if (repo_dir / ".git").is_dir() and not repo_dir.is_symlink():
            try:
                repos[name] = {"status": "ok", "commit": run("git", "-C", repo_dir, "rev-parse", "HEAD", capture=True).strip()}
            except (OSError, subprocess.SubprocessError) as exc:
                repos[name] = {"status": "error", "reason": str(exc)}
        else:
            repos[name] = {"status": "unavailable", "path": str(repo_dir)}

    node_pkgs = {}
    node_bin = shutil.which("node")
    for pkg in ("hyperframes", "remotion", "@remotion/cli"):
        pkg_json = MODULES / pkg / "package.json"
        if pkg_json.is_file():
            try:
                node_pkgs[pkg] = json.loads(pkg_json.read_text(encoding="utf-8"))["version"]
            except (OSError, ValueError, KeyError) as exc:
                node_pkgs[pkg] = f"error: {exc}"
        else:
            node_pkgs[pkg] = None

    import blender_plugin
    import shot_plugins
    plugins = {
        "blender": "available" if blender_plugin._binary() else "unavailable",
        **{k: shot_plugins.doctor(k)["status"] for k in ("vhs", "manim", "effectcraft", "auto-editor")},
    }
    return {
        "runtime_home": str(HOME),
        "browser": chrome or "engine_default",
        "native_ffmpeg_pipeline": {"status": native_status, "tools": ffmpeg_ok},
        "analyze_probe": repos["GPT-code-video-skills"],
        "web_engines": {
            "node_binary": node_bin,
            "checkouts": {k: repos[k] for k in ("hyperframes", "remotion")},
            "packages": node_pkgs,
            "ready": bool(node_bin and all(isinstance(node_pkgs.get(k), str) and not str(node_pkgs[k]).startswith("error:")
                                           for k in ("hyperframes", "remotion", "@remotion/cli"))),
        },
        "optional_shot_plugins": plugins,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    import polyhaven
    polyhaven.add_commands(sub)
    b_doc = sub.add_parser("blender-doctor")
    b_doc.add_argument("--probe-render", action="store_true")
    b_doc.add_argument("--engine", choices=("auto", "cycles_cpu", "cycles_metal", "eevee"), default="auto")
    shot3d = sub.add_parser("render-3d")
    shot3d.add_argument("scene", type=Path)
    shot3d.add_argument("out_dir", type=Path)
    shot3d.add_argument("--id", default="rendered3d")
    shot3d.add_argument("--base-assets", type=Path)
    shot3d.add_argument("--rights-confirmed", action="store_true")

    for plugin_name in ("vhs", "manim", "effectcraft", "auto-editor"):
        sub.add_parser(f"{plugin_name}-doctor")
    for plugin_name, default_id in (("vhs", "terminal_demo"), ("manim", "math_shot"), ("effectcraft", "fx_shot")):
        p_cmd = sub.add_parser(f"render-{plugin_name}")
        p_cmd.add_argument("spec", type=Path)
        p_cmd.add_argument("out_dir", type=Path)
        p_cmd.add_argument("--id", default=default_id)
        p_cmd.add_argument("--base-assets", type=Path)

    rc = sub.add_parser("rough-cut")
    rc.add_argument("source_video", type=Path)
    rc.add_argument("out_dir", type=Path)
    rc.add_argument("--id", default="roughcut")
    rc.add_argument("--audio-threshold", type=float, default=0.03)
    rc.add_argument("--motion-threshold", type=float, default=0.0)
    rc.add_argument("--margin-ms", type=int, default=200)
    rc.add_argument("--base-assets", type=Path)

    ap_cmd = sub.add_parser("autopilot")
    ap_cmd.add_argument("spec", type=Path)
    ap_cmd.add_argument("out_dir", type=Path)
    ap_cmd.add_argument("--base-assets", type=Path)
    ap_cmd.add_argument("--reuse-from", type=Path)
    ap_cmd.add_argument("--port", type=int, default=3900)
    ap_cmd.add_argument("--no-auto-serve", action="store_true")

    wb_cmd = sub.add_parser("workbench")
    wb_cmd.add_argument("spec", type=Path)
    wb_cmd.add_argument("out_dir", type=Path)
    wb_cmd.add_argument("--base-assets", type=Path)

    rb_cmd = sub.add_parser("reburn-captions")
    rb_cmd.add_argument("delivery_dir", type=Path)
    rb_cmd.add_argument("out_dir", type=Path)
    rb_cmd.add_argument("--timeline", type=Path, default=None)
    rb_cmd.add_argument("--captions", type=Path, default=None)
    rb_cmd.add_argument("--lang", choices=("both", "zh", "en"), default="both")
    rb_cmd.add_argument("--caption-preset", choices=("clean_sans", "cinema", "warm_gold", "tech_cyan"),
                        default=None)

    sfx_cmd = sub.add_parser("synthesize-sfx")
    sfx_cmd.add_argument("preset", choices=SFX_CHOICES)
    sfx_cmd.add_argument("out_dir", type=Path)
    sfx_cmd.add_argument("--id", default=None)
    sfx_cmd.add_argument("--base-assets", type=Path)

    foley_cmd = sub.add_parser("import-foley", allow_abbrev=False,
                               help="Import a reviewed, authorized local WAV or FLAC effect")
    foley_cmd.add_argument("input", type=Path)
    foley_cmd.add_argument("out_dir", type=Path)
    foley_cmd.add_argument("--id", required=True)
    foley_cmd.add_argument("--source", choices=("local", "mmaudio"), required=True)
    foley_cmd.add_argument("--license", required=True, help="Rights basis for this sound")
    foley_cmd.add_argument("--attribution", required=True)
    foley_cmd.add_argument("--rights-confirmed", action="store_true", required=True)
    foley_cmd.add_argument("--no-music-or-voice-confirmed", action="store_true", required=True,
                           help="Confirm listening to the full clip and finding no music or voice")
    foley_cmd.add_argument("--noncommercial-confirmed", action="store_true", help="Required for MMAudio")
    foley_cmd.add_argument("--base-assets", type=Path)

    ln_cmd = sub.add_parser("loudnorm")
    ln_cmd.add_argument("video", type=Path)
    ln_cmd.add_argument("output", type=Path)
    ln_cmd.add_argument("--target-i", type=float, default=-16.0)
    ln_cmd.add_argument("--target-tp", type=float, default=-1.5)
    ln_cmd.add_argument("--target-lra", type=float, default=11.0)

    doc_cmd = sub.add_parser("doctor")
    doc_cmd.add_argument("--require-web", action="store_true", help="Exit nonzero if Node/HyperFrames/Remotion checkouts are absent")

    create = sub.add_parser("init")
    create.add_argument("engine", choices=ENTRIES)
    create.add_argument("project", type=Path)
    create.add_argument("--timeline", type=Path, help="Build a multi-shot audio_first project")
    for action in ("search-assets", "fetch-assets", "register-image"):
        source = sub.add_parser(action)
        if action == "register-image":
            source.add_argument("receipt", type=Path)
            source.add_argument("--id", required=True)
            source.add_argument("--rights-confirmed", action="store_true", required=True)
        else:
            source.add_argument("query")
            source.add_argument("--allow-tun-fake-ip", action="store_true")
            source.add_argument("--kind", choices=("image", "video"), default="image")
            source.add_argument("--sources", nargs="+", choices=(
                "openverse", "wikimedia", "internet_archive", "nasa", "pexels", "pixabay"))
            source.add_argument("--limit", type=int, choices=range(1, 21), default=5)
            if action == "fetch-assets":
                source.add_argument("--id", action="append", required=True)
                source.add_argument("--confirm-provider-terms", action="store_true")
        if action != "search-assets":
            source.add_argument("out_dir", type=Path)
            source.add_argument("--base-assets", type=Path)
    export = sub.add_parser("render")
    export.add_argument("project", type=Path)
    export.add_argument("output", type=Path)
    export.add_argument("--composition", default="Film")
    export.add_argument("--audio", type=Path, help="Replace soundtrack with narration that fits the video")
    analyze = sub.add_parser("analyze")
    analyze.add_argument("input", type=Path)
    analyze.add_argument("output", type=Path)
    for action, fields in (
        ("validate", ("storyboard", "assets", "jobs")),
        ("plan", ("storyboard", "assets", "takes", "timeline")),
        ("compose", ("timeline", "out_dir")),
        ("verify", ("timeline", "video", "out_dir")),
    ):
        command = sub.add_parser(action)
        for field in fields:
            command.add_argument(field, type=Path)
        if action == "plan":
            command.add_argument("--transcript", type=Path)
            command.add_argument("--narration-words", type=Path)
        if action == "compose":
            command.add_argument("--caption-style", choices=("srt", "ass_karaoke"), default="srt")
            command.add_argument("--caption-preset",
                                 choices=("clean_sans", "cinema", "warm_gold", "tech_cyan"), default=None)
    args = parser.parse_args()

    if args.action == "doctor":
        report = layered_doctor()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["native_ffmpeg_pipeline"]["status"] != "ok":
            raise SystemExit(2)
        if args.require_web and not report["web_engines"]["ready"]:
            raise SystemExit(2)
        return

    if args.action in ("vhs-doctor", "manim-doctor", "effectcraft-doctor", "auto-editor-doctor"):
        import shot_plugins
        kind = args.action[:-len("-doctor")]
        result = shot_plugins.doctor(kind)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        if result.get("status") != "ok":
            raise SystemExit(2)
        return

    if args.action in ("render-vhs", "render-manim", "render-effectcraft"):
        import shot_plugins
        kind = args.action[len("render-"):]
        result = shot_plugins.render_shot(kind, args.spec, args.out_dir, asset_id=args.id,
                                          base_assets=args.base_assets, configure=configure)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        if result.get("status") != "ok":
            raise SystemExit(2)
        return

    if args.action == "rough-cut":
        import shot_plugins
        result = shot_plugins.rough_cut(
            args.source_video, args.out_dir, asset_id=args.id,
            audio_threshold=args.audio_threshold, motion_threshold=args.motion_threshold,
            margin_ms=args.margin_ms, base_assets=args.base_assets, configure=configure,
        )
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        if result.get("status") != "ok":
            raise SystemExit(2)
        return

    if args.action == "autopilot":
        import autopilot
        configure()
        result = autopilot.run_autopilot(
            args.spec, args.out_dir, base_assets=args.base_assets,
            port=args.port, auto_serve=not args.no_auto_serve,
            reuse_from=args.reuse_from,
        )
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        if result.get("status") in ("partial", "needs_rewrite", "blocked", "failed", "fail", "error"):
            raise SystemExit(2)
        return

    if args.action == "workbench":
        import workbench
        configure()
        result = workbench.export_workbench(args.spec, args.out_dir, base_assets=args.base_assets)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        if result.get("status") in ("partial", "blocked", "failed", "fail", "error"):
            raise SystemExit(2)
        return

    if args.action == "reburn-captions":
        import captions
        configure()
        result = captions.reburn_captions(
            args.delivery_dir, args.out_dir, timeline_path=args.timeline,
            captions_patch=args.captions, lang=args.lang, caption_preset=args.caption_preset,
        )
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        if result.get("status") in ("partial", "blocked", "failed", "fail", "error"):
            raise SystemExit(2)
        return

    if args.action == "synthesize-sfx":
        import sfx_synth
        result = sfx_synth.synthesize_sfx(args.preset, args.out_dir, asset_id=args.id, base_assets=args.base_assets)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return

    if args.action == "import-foley":
        import foley
        configure()
        result = foley.import_foley(
            args.input, args.out_dir, asset_id=args.id, source=args.source,
            license_text=args.license, attribution=args.attribution, base_assets=args.base_assets,
            rights_confirmed=args.rights_confirmed, no_music_or_voice_confirmed=args.no_music_or_voice_confirmed,
            noncommercial_confirmed=args.noncommercial_confirmed,
        )
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return

    if args.action == "loudnorm":
        import qc
        configure()
        result = qc.loudnorm_delivery(args.video, args.output, target_i=args.target_i,
                                      target_tp=args.target_tp, target_lra=args.target_lra)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        if result.get("status") in ("partial", "blocked", "failed", "error"):
            raise SystemExit(2)
        return

    if args.action in ("blender-doctor", "render-3d", "polyhaven-search", "polyhaven-fetch"):
        if args.action.startswith("polyhaven-"):
            result = polyhaven.execute(args)
        else:
            import blender_plugin
            result = blender_plugin.execute(args, configure)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        if result.get("status") in ("unavailable", "blocked", "failed", "error"):
            raise SystemExit(2)
        return
    if args.action in ("search-assets", "fetch-assets", "register-image"):
        import asset_registry
        if args.action != "search-assets":
            configure()
        result = asset_registry.execute(args)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return
    if args.action in ("validate", "plan", "compose", "verify"):
        import timeline
        configure()
        if args.action == "validate":
            jobs = timeline.validate(args.storyboard, args.assets, args.jobs)
            receipt = dict(status="ok", output=str(args.jobs), count=len(jobs["jobs"]))
        elif args.action == "plan":
            plan = timeline.plan(args.storyboard, args.assets, args.takes, args.timeline,
                                 args.transcript, args.narration_words)
            receipt = dict(status="ok", output=str(args.timeline), duration_us=plan["duration_us"],
                           mode=plan["mode"], total_frames=plan["total_frames"])
        else:
            import compose
            if args.action == "compose":
                kwargs = dict(caption_style=args.caption_style)
                if args.caption_preset is not None:
                    kwargs["caption_preset"] = args.caption_preset
                receipt = compose.compose(args.timeline, args.out_dir, **kwargs)
            else:
                receipt = compose.verify(args.timeline, args.video, args.out_dir)
        print(json.dumps(receipt, ensure_ascii=False, allow_nan=False))
        if receipt.get("status") in ("partial", "needs_rewrite", "blocked", "failed", "fail"):
            raise SystemExit(2)
        return
    chrome = configure(require_node=args.action in ("init", "render"))
    if args.action in ("init", "render"):
        from timeline import safe_path
        args.project = safe_path(args.project)
        if args.action == "render":
            args.output = safe_path(args.output)
            if args.audio:
                args.audio = safe_path(args.audio)
            for entry in ENTRIES.values():
                safe_path(args.project / entry)
    if args.action == "init":
        if args.timeline:
            import project
            project.build(args.timeline, args.project, args.engine, init)
        else:
            init(args.project, args.engine)
    elif args.action == "render":
        render(args, chrome)
    elif args.action == "analyze":
        configure()
        run(sys.executable, Path(__file__).with_name("analyze.py"), args.input, args.output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as exc:
        status = "needs_rewrite" if str(exc).startswith("needs_rewrite") else "blocked"
        sys.exit(json.dumps({"status": status, "reason": str(exc)}, ensure_ascii=False))
