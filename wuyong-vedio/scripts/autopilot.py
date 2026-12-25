"""Compile one local animation specification into a measured, verified film."""
from fractions import Fraction
from math import ceil
import os
from pathlib import Path
import re
import subprocess
import sys

import canvas_renderer
import compose
import qc
import sfx_synth
import timeline


def _script(spec):
    lexicon = spec.get("lexicon", {})
    keys = sorted((k for k in lexicon if len(k) <= 4096), key=lambda k: (-len(k), k))
    pattern = re.compile("|".join(map(re.escape, keys))) if keys else None
    scenes, jobs = [], []
    style = spec.get("caption_style", "srt")
    for scene in spec["scenes"]:
        text = scene["text"]
        caption = scene.get("caption_text") or text
        if pattern:
            # Match the original script only. Never expand a replacement again.
            growth = sum(len(lexicon[m[0]]) - len(m[0]) for m in pattern.finditer(text))
            if len(text) + growth > 4096:
                raise ValueError("Pronunciation expansion exceeds the narration limit")
            text = pattern.sub(lambda m: lexicon[m[0]], text)
        if "caption_text" in scene or caption != text:
            style = "srt"
        shot = dict(id=scene["id"], text=text, caption_text=caption, shot_type="stock_video",
                    asset_ids=["anim_" + scene["id"]], pause_ms=scene.get("pause_ms", 250))
        # Match timeline._prepare field order, including a per-scene override.
        # The voice batch receipt binds the exact serialized bytes of jobs.json.
        job = dict(id=shot["id"], text=text, **spec["tts"])
        if "instruct" in scene:
            job["instruct"] = shot["instruct"] = scene["instruct"]
        jobs.append(job)
        scenes.append(shot)
    board = dict(schema_version=1, mode="audio_first", tts=spec["tts"], scenes=scenes,
                 canvas=spec.get("canvas", dict(width=1280, height=720)),
                 fps=spec.get("fps", dict(num=30, den=1)), caption_style=style,
                 motion_preset=spec.get("motion_preset", "explainer_geometric"))
    timeline._check("storyboard", board)
    return board, dict(schema_version=1, jobs=jobs)


def _measure(board, jobs, jobs_path, takes_path):
    takes, _ = timeline._load(takes_path)
    rows = takes.get("takes")
    if (takes.get("jobs_sha256") != timeline.sha256(jobs_path)
            or not isinstance(rows, list) or len(rows) != len(jobs)):
        raise ValueError("Missing takes or jobs digest mismatch")
    fps = Fraction(board["fps"]["num"], board["fps"]["den"])
    cursor, frame = Fraction(0), 0
    counts, starts = [], []
    for i, (job, take, shot) in enumerate(zip(jobs, rows, board["scenes"])):
        duration = timeline._take_duration(job, take)
        starts.append(round(cursor * timeline.US))
        cursor += duration + Fraction(shot["pause_ms"], 1000)
        # timeline._compile rounds cumulative rational boundaries, never the
        # individual durations. Only the last boundary is rounded upward.
        end = (ceil if i + 1 == len(jobs) else round)(cursor * fps)
        if end <= frame or duration < Fraction(1, 1000):
            raise ValueError("Scene too short to represent on timeline")
        counts.append(end - frame)
        frame = end
    return counts, starts, round(frame * timeline.RATE / fps)


def _effects(spec, starts, samples, stages, assets):
    events, warnings, generated = [], [], {}
    used = set(timeline._by_id(assets["items"]))
    for i, (scene, start) in enumerate(zip(spec["scenes"], starts)):
        preset = scene.get("sfx_preset")
        if preset == "none" or (not preset and not spec.get("auto_sfx", True)):
            continue
        # Preserve an explicit preset. For a short automatic shot, try a
        # shorter transient before omitting an effect that would overrun.
        choices = [preset] if preset else ["whoosh_soft" if i else "glass_chime", "ui_pop", "soft_click"]
        for name in choices:
            duration, peak = sfx_synth.PRESETS[name][:2]
            offset = peak * 1000 if i and start >= peak * 1000 else 0
            first = round(Fraction((start - offset) * timeline.RATE, timeline.US))
            if first + duration * timeline.RATE // 1000 <= samples:
                break
        else:
            warnings.append(dict(scene_id=scene["id"], preset=choices[0], reason="insufficient_duration"))
            continue
        if name not in generated:
            key = "sfx_" + name
            if key in used:
                raise ValueError(f"Duplicate SFX asset id: {key}")
            result = sfx_synth.synthesize_sfx(name, stages / "sfx" / name, asset_id=key)
            ledger, _ = timeline._load(result["assets"])
            assets["items"].extend(ledger["items"])
            generated[name] = key
        events.append(dict(id="fx_" + scene["id"], asset_id=generated[name],
                           scene_id=scene["id"], anchor="start", sync_offset_us=offset,
                           gain_db=-8 if i else -10, under_voiceover_db=-16, allow_speech_overlap=True))
    return events, warnings


def run_autopilot(spec_path: Path | str, out_dir: Path | str, *,
                  base_assets: Path | str | None = None, voice_script: Path | str | None = None,
                  port: int = 3900, auto_serve: bool = True) -> dict:
    spec, source = timeline._load(spec_path)
    canvas_renderer.validate_spec(spec)
    board, batch = _script(spec)
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid TCP port")
    entry = (Path(__file__).resolve().parents[2] / "wuyong-voice/scripts/voice.py"
             if voice_script is None else timeline.safe_path(voice_script))
    if not entry.is_file():
        raise ValueError("Missing wuyong-voice batch entry point")
    if base_assets is not None:
        base_assets = timeline.safe_path(base_assets)
    target = timeline.safe_path(out_dir)
    target.mkdir(parents=True, exist_ok=False)
    stages = target / "stages"
    if "facts" in spec:
        # The schema requires non-blank claims, source URLs and quotes.
        # Record completeness only. No online source verification is implied.
        timeline._write(stages / "facts_verified.json", dict(
            schema_version=1, check="required_fields_only", facts=spec["facts"]))

    jobs_path, speech = stages / "jobs.json", stages / "speech"
    timeline._write(jobs_path, batch)
    cmd = [sys.executable, "-B", str(entry), "batch", str(jobs_path), str(speech), "--port", str(port)]
    if auto_serve:
        cmd.append("--auto-serve")
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE)
    takes_path = speech / "takes.json"
    counts, starts, samples = _measure(board, batch["jobs"], jobs_path, takes_path)
    animation = canvas_renderer.render_animated_scenes(
        spec, counts, stages / "animation", base_assets=base_assets)
    assets, _ = timeline._load(animation["assets"])
    board["sfx"], warnings = _effects(spec, starts, samples, stages, assets)
    assets_path, board_path = stages / "merged_assets.json", stages / "storyboard.json"
    timeline._write(assets_path, assets)
    timeline._write(board_path, board)
    plan_path = stages / "timeline.json"
    timeline.plan(board_path, assets_path, takes_path, plan_path)
    delivery = compose.compose(plan_path, stages / "delivery", caption_style=board["caption_style"])
    film = timeline.safe_path(delivery["video"])
    review = stages / "review"
    verified = compose.verify(plan_path, film, review)
    statuses = [delivery["status"], verified["status"]]
    normalized = None
    if "loudnorm_lufs" in spec:
        report = qc.loudnorm_delivery(film, target / "film_loudnorm.mp4", target_i=float(spec["loudnorm_lufs"]))
        timeline._write(stages / "loudnorm.json", report)
        normalized = report["output"]
        statuses.append(report["status"])
    video = timeline.safe_path(target / "film.mp4")
    os.link(film, video)
    return timeline._write(target / "autopilot_receipt.json", dict(
        schema_version=1, status="ok" if all(s == "ok" for s in statuses) and not warnings else "partial",
        spec=source, video=str(video), sha256=verified["sha256"], loudnorm_video=normalized,
        timeline=str(plan_path), timeline_sha256=delivery["timeline_sha256"], srt=delivery["srt"],
        verification=str(review / "verification.json"), contact_sheet=verified["qc"]["contact_sheet"],
        preview_html=animation["preview"], overflow_warnings=animation.get("overflow_warnings", []),
        facts_count=len(spec.get("facts", [])), sfx_warnings=warnings))
