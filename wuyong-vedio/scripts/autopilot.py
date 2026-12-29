"""Compile one local animation specification into a measured, verified film."""
import errno
from fractions import Fraction
import hashlib
from math import ceil
import os
from pathlib import Path
import re
import shutil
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
        visual = scene["visual"]
        if visual["kind"] == "external_clip":
            shot = dict(id=scene["id"], text=text, caption_text=caption, shot_type="stock_video",
                        asset_ids=[visual["asset_id"]], clip_in_us=visual.get("clip_in_us", 0),
                        pause_ms=scene.get("pause_ms", 250))
        else:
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
    if "caption_preset" in spec:
        board["caption_preset"] = spec["caption_preset"]
    if "transition" in spec:
        board["transition"] = dict(kind=spec["transition"]["kind"],
                                    frames=spec["transition"].get("frames", 6))
    timeline._check("storyboard", board)
    return board, dict(schema_version=1, jobs=jobs)


def _job_key(job):
    text_hash = hashlib.sha256(job["text"].encode()).hexdigest()
    return (job["language"], job["model"], job["voice"], float(job["speed"]),
            job.get("instruct"), text_hash)


def _cached_takes(reuse_from: Path | None) -> dict:
    if reuse_from is None:
        return {}
    base = timeline.safe_path(reuse_from)
    candidates = [base / "stages/speech/takes.json", base / "speech/takes.json", base / "takes.json"]
    takes_file = next((p for p in candidates if p.is_file() and not p.is_symlink()), None)
    if takes_file is None:
        return {}
    try:
        data, _ = timeline._load(takes_file)
    except ValueError:
        return {}
    rows = data.get("takes")
    if not isinstance(rows, list):
        return {}
    cache = {}
    speech_dir = takes_file.parent
    for idx, row in enumerate(rows):
        if not isinstance(row, dict) or row.get("status") != "ok":
            continue
        try:
            expected_wav = timeline.safe_path(speech_dir / f"take-{idx + 1:04d}.wav")
            wav_path = timeline._local(row["wav"])
            if wav_path != expected_wav or not wav_path.is_file():
                continue
            if timeline.sha256(wav_path) != row.get("sha256"):
                continue
            key = (row["language"], row["model"], row["voice"], float(row["speed"]),
                   row.get("instruct"), row["text_hash"])
            cache.setdefault(key, (row, wav_path))
        except (KeyError, TypeError, ValueError):
            continue
    return cache


def _prepare_speech(batch, jobs_path, speech, *, entry, port, auto_serve, reuse_from):
    jobs = batch["jobs"]
    cache = _cached_takes(reuse_from)
    if not cache:
        cmd = [sys.executable, "-B", str(entry), "batch", str(jobs_path), str(speech), "--port", str(port)]
        if auto_serve:
            cmd.append("--auto-serve")
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE)
        return speech / "takes.json", [dict(scene_id=j["id"], reused=False) for j in jobs]

    speech.mkdir(parents=True, exist_ok=False)
    misses, miss_indices = [], []
    assembled = [None] * len(jobs)
    reuse_log = []
    for idx, job in enumerate(jobs):
        hit = cache.get(_job_key(job))
        if hit is not None:
            old_row, old_wav = hit
            dest = speech / f"take-{idx + 1:04d}.wav"
            shutil.copyfile(old_wav, dest)
            row = dict(id=job["id"], text_hash=old_row["text_hash"], language=job["language"],
                       model=job["model"], voice=job["voice"], speed=job["speed"], status="ok",
                       wav=dest.relative_to(Path.cwd()).as_posix(), sha256=timeline.sha256(dest),
                       sample_count=old_row["sample_count"], rate=old_row["rate"])
            if "instruct" in job:
                row["instruct"] = job["instruct"]
            # Verify copied WAV measurements match job before trusting cache hit.
            timeline._take_duration(job, row)
            assembled[idx] = row
            reuse_log.append(dict(scene_id=job["id"], reused=True))
        else:
            misses.append(job)
            miss_indices.append(idx)
            reuse_log.append(dict(scene_id=job["id"], reused=False))

    if misses:
        miss_jobs_path = speech.parent / "jobs_miss.json"
        miss_dir = speech.parent / "speech_miss"
        timeline._write(miss_jobs_path, dict(schema_version=1, jobs=misses))
        cmd = [sys.executable, "-B", str(entry), "batch", str(miss_jobs_path), str(miss_dir), "--port", str(port)]
        if auto_serve:
            cmd.append("--auto-serve")
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE)
        miss_takes, _ = timeline._load(miss_dir / "takes.json")
        for idx, job, row in zip(miss_indices, misses, miss_takes["takes"]):
            src_wav = timeline._local(row["wav"])
            dest = speech / f"take-{idx + 1:04d}.wav"
            shutil.copyfile(src_wav, dest)
            updated = dict(row, id=job["id"], wav=dest.relative_to(Path.cwd()).as_posix(),
                           sha256=timeline.sha256(dest))
            timeline._take_duration(job, updated)
            assembled[idx] = updated

    takes_path = speech / "takes.json"
    timeline._write(takes_path, dict(
        schema_version=1, jobs_sha256=timeline.sha256(jobs_path), takes=assembled))
    return takes_path, reuse_log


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


def _foley_sources(spec, base_assets):
    """Validate referenced WAVs before invoking TTS. Never launch a model here."""
    requested = [scene["foley"] for scene in spec["scenes"] if "foley" in scene]
    if not requested:
        return {}
    items = timeline._by_id(canvas_renderer._base_ledger(base_assets)["items"])
    sources = {}
    for cue in requested:
        key = cue["asset_id"]
        if type(cue.get("offset_us", 0)) is not int:
            raise ValueError("Foley offset must be integer microseconds")
        if key in sources:
            continue
        item = items.get(key)
        if not item or item["kind"] != "audio" or not item["path"].lower().endswith(".wav"):
            raise ValueError(f"Expected a registered Foley WAV: {key}")
        length = timeline._sfx_length(timeline._local(item["path"]))
        if length < 1:
            raise ValueError("Empty Foley after resampling")
        sources[key] = (item, length)
    return sources


def _foley_events(spec, board, counts, sources):
    # The visible cut can precede or follow the narration by half a frame.
    fps = Fraction(board["fps"]["num"], board["fps"]["den"])
    events = []
    frame = 0
    for index, (scene, count) in enumerate(zip(spec["scenes"], counts)):
        first = frame
        frame += count
        if "foley" not in scene:
            continue
        cue = scene["foley"]
        key = cue["asset_id"]
        at = round(first * timeline.US / fps) + cue.get("offset_us", 0)
        start = round(Fraction(at * timeline.RATE, timeline.US))
        if start + sources[key][1] > round(frame * timeline.RATE / fps):
            raise ValueError(f"Foley exceeds shot {scene['id']}: shorten the sound or reduce offset_us")
        events.append(dict(id=f"foley_{index+1}", asset_id=key, at_us=at,
                           gain_db=cue.get("gain_db", -8),
                           under_voiceover_db=cue.get("under_voiceover_db", -16),
                           allow_speech_overlap=cue.get("allow_speech_overlap", True)))
    return events


def _effects(spec, starts, samples, stages, assets):
    events, warnings, generated = [], [], {}
    used = set(timeline._by_id(assets["items"]))
    for i, (scene, start) in enumerate(zip(spec["scenes"], starts)):
        if "foley" in scene:
            continue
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


def _attach_bgm(spec, stages, assets, board):
    if "bgm" not in spec:
        return
    cfg = spec["bgm"]
    used = set(timeline._by_id(assets["items"]))
    if "preset" in cfg:
        key = "bgm_ambient_pad"
        if key in used:
            raise ValueError(f"Duplicate BGM asset id: {key}")
        pad = sfx_synth.synthesize_ambient_pad(8000, stages / "bgm_pad", asset_id=key)
        ledger, _ = timeline._load(pad["assets"])
        assets["items"].extend(ledger["items"])
        board["bgm"] = dict(asset_id=key, gain_db=cfg.get("gain_db", -20),
                            duck_db=cfg.get("duck_db", -10), fade_in_ms=cfg.get("fade_in_ms", 800),
                            fade_out_ms=cfg.get("fade_out_ms", 1500), loop=True)
    else:
        board["bgm"] = dict(asset_id=cfg["asset_id"], gain_db=cfg.get("gain_db", -18),
                            duck_db=cfg.get("duck_db", -10), fade_in_ms=cfg.get("fade_in_ms", 800),
                            fade_out_ms=cfg.get("fade_out_ms", 1500), loop=cfg.get("loop", False))


def _cover_frame(plan, cover_spec):
    scenes = plan["scenes"]
    target_scene = scenes[min(1, len(scenes) - 1)]
    at = 0.7
    if cover_spec:
        at = float(cover_spec.get("at", 0.7))
        if "scene_id" in cover_spec:
            target_scene = timeline._by_id(scenes)[cover_spec["scene_id"]]
    span = max(1, target_scene["end_frame"] - target_scene["start_frame"])
    offset = min(span - 1, max(0, round((span - 1) * at)))
    return target_scene["start_frame"] + offset


def _link_or_copy(src: Path, dst: Path, expected_sha: str | None = None):
    try:
        os.link(src, dst)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
        shutil.copyfile(src, dst)
        if expected_sha and timeline.sha256(dst) != expected_sha:
            raise ValueError("Media digest changed during cross-device copy")


def run_autopilot(spec_path: Path | str, out_dir: Path | str, *,
                  base_assets: Path | str | None = None, voice_script: Path | str | None = None,
                  port: int = 3900, auto_serve: bool = True,
                  reuse_from: Path | str | None = None) -> dict:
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
    if reuse_from is not None:
        reuse_from = timeline.safe_path(reuse_from)
    sources = _foley_sources(spec, base_assets)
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
    takes_path, tts_reuse = _prepare_speech(
        batch, jobs_path, speech, entry=entry, port=port,
        auto_serve=auto_serve, reuse_from=reuse_from)
    counts, starts, samples = _measure(board, batch["jobs"], jobs_path, takes_path)
    foley = _foley_events(spec, board, counts, sources)
    render_kwargs = dict(base_assets=base_assets)
    if reuse_from is not None:
        render_kwargs["reuse_from"] = reuse_from
    animation = canvas_renderer.render_animated_scenes(
        spec, counts, stages / "animation", **render_kwargs)
    assets, _ = timeline._load(animation["assets"])
    if sources:
        rendered = timeline._by_id(assets["items"])
        if any(rendered.get(key) != item for key, (item, _) in sources.items()):
            raise ValueError("Foley ledger changed during rendering")
    _attach_bgm(spec, stages, assets, board)
    board["sfx"], warnings = _effects(spec, starts, samples, stages, assets)
    board["sfx"].extend(foley)
    assets_path, board_path = stages / "merged_assets.json", stages / "storyboard.json"
    timeline._write(assets_path, assets)
    timeline._write(board_path, board)
    plan_path = stages / "timeline.json"
    plan_doc = timeline.plan(board_path, assets_path, takes_path, plan_path)
    compose_kwargs = dict(caption_style=board["caption_style"])
    if "caption_preset" in board:
        compose_kwargs["caption_preset"] = board["caption_preset"]
    delivery = compose.compose(plan_path, stages / "delivery", **compose_kwargs)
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
    _link_or_copy(film, video, verified["sha256"])
    clean_out, clean_sha = None, delivery.get("clean_sha256")
    if delivery.get("clean_video"):
        clean_src = timeline.safe_path(delivery["clean_video"])
        if clean_src.is_file():
            clean_dest = timeline.safe_path(target / "film_clean.mp4")
            _link_or_copy(clean_src, clean_dest, clean_sha)
            clean_out = str(clean_dest)
    cover_source = clean_out or str(video)
    cover_info = qc.extract_cover(cover_source, target / "cover.png",
                                  frame_index=_cover_frame(plan_doc, spec.get("cover")))
    render_reuse = animation.get("reuse", [
        dict(scene_id=s["id"], kind=s["visual"]["kind"], reused=False, cache_key=None)
        for s in spec["scenes"]
    ])
    reuse_summary = dict(
        tts_reused=sum(1 for r in tts_reuse if r["reused"]),
        render_reused=sum(1 for r in render_reuse if r.get("reused")),
        total_scenes=len(spec["scenes"]),
        tts=tts_reuse,
        render=render_reuse,
    )
    # Keep authored sounds traceable to the final picture and measured voice take.
    sound_log = []
    for scene, shot, clip in zip(spec["scenes"], animation["shots"], plan_doc["scenes"]):
        if "foley" in scene:
            cue = scene["foley"]
            item = sources[cue["asset_id"]][0]
            sound_log.append(dict(scene_id=scene["id"], asset_id=item["id"], sha256=item["sha256"],
                                  license=item.get("license"), attribution=item.get("attribution"),
                                  offset_us=cue.get("offset_us", 0), start_frame=clip["start_frame"],
                                  clip_in_us=shot.get("clip_in_us", 0), picture_sha256=shot["sha256"],
                                  voice_sha256=clip["sha256"]))
    return timeline._write(target / "autopilot_receipt.json", dict(
        schema_version=1, status="ok" if all(s == "ok" for s in statuses) and not warnings else "partial",
        spec=source, video=str(video), sha256=verified["sha256"],
        clean_video=clean_out, clean_sha256=clean_sha,
        loudnorm_video=normalized, cover=cover_info,
        timeline=str(plan_path), timeline_sha256=delivery["timeline_sha256"], srt=delivery["srt"],
        verification=str(review / "verification.json"), contact_sheet=verified["qc"]["contact_sheet"],
        preview_html=animation["preview"], overflow_warnings=animation.get("overflow_warnings", []),
        foley=sound_log, facts_count=len(spec.get("facts", [])), sfx_warnings=warnings, reuse=reuse_summary))
