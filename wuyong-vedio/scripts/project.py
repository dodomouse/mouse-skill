"""Compile validated timelines into self-contained media plus trusted template code."""
from fractions import Fraction
from html import escape
import json
from pathlib import Path
import shutil
from string import Template
import sys
import wave

import compose
import timeline

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _hyperframes(plan, files):
    fps = Fraction(plan["fps"]["num"], plan["fps"]["den"])
    clips = []
    for i, scene in enumerate(plan["scenes"]):
        start = scene["start_frame"] / fps
        length = scene["end_frame"] / fps - start
        attrs = (f'id="s{i}" class="clip shot" data-start="{float(start):.12f}" '
                 f'data-duration="{float(length):.12f}" data-track-index="0"')
        kind = scene.get("shot_type", "still")
        if kind == "stock_video":
            offset = scene.get("clip_in_us", 0) / 1e6
            clips.append(f'<video {attrs} src="{files[i][0]}" data-media-start="{offset}" muted playsinline></video>')
        elif kind == "data_card":
            card = scene["card"]
            # A single timed row with inline text keeps the editor's shot track flat.
            points = "".join(f'<span role="listitem">{escape(p)}</span>' for p in card["points"])
            clips.append(f'<section {attrs}><span class="orbit" aria-hidden="true"></span>'
                         f'<span class="copy"><span role="heading" aria-level="1">{escape(card["title"])}</span>'
                         f'<span role="list">{points}</span></span></section>')
        else:
            images = "".join(f'<img src="{name}" alt="">' for name in files[i])
            clips.append(f'<div {attrs}>{images}</div>')
    for i, cue in enumerate(plan["cues"]):
        start, end = cue["start_us"] / 1e6, cue["end_us"] / 1e6
        words = cue.get("words", [])
        if "".join(w["word"] for w in words) != cue["text"]:
            words = []
        text = "".join(f'<span id="w{i}-{j}">{escape(w["word"])}</span>'
                       for j, w in enumerate(words)) or escape(cue["text"])
        clips.append(f'<aside class="clip" id="c{i}" data-start="{start}" data-duration="{end-start:.6f}" '
                     f'data-track-index="1"><strong>{text}</strong></aside>')
    # No author data is executable. Escape end tags even in the inert JSON node.
    payload = json.dumps(plan, ensure_ascii=True).replace("<", r"\u003c")
    return Template((TEMPLATES / "timeline.html").read_text("utf-8")).substitute(
        plan=payload, clips="\n".join(clips), fps=str(fps), **plan["canvas"],
        duration=f'{float(plan["total_frames"]/fps):.12f}')


def build(path, folder, engine, init):
    plan = timeline.revalidate(path)
    if plan["mode"] != "audio_first":
        raise ValueError("Use compose to preserve the source PTS in video_first")
    folder = timeline.safe_path(folder)
    init(folder, engine, blank=True)
    public = folder if engine == "hyperframes" else folder / "public"
    media = public / "media"
    media.mkdir(parents=True)
    files, names = [], {}
    for scene in plan["scenes"]:
        files.append([])
        for key in ("image", "second_image"):
            if not scene.get(key):
                continue
            src = timeline._local(scene[key])
            if src not in names:
                suffix = src.suffix.lower()
                if suffix not in {".jpg", ".jpeg", ".webp", ".png", ".mov", ".mp4", ".webm", ".mkv", ".avi"}:
                    raise ValueError("Unsupported template media extension")
                names[src] = f"media/shot-{len(names)}{suffix}"
                with src.open("rb") as origin, timeline.safe_path(public / names[src]).open("xb") as out:
                    shutil.copyfileobj(origin, out)
            files[-1].append(names[src])
    mix = compose._mix(plan, compose._narration(plan))
    if sys.byteorder != "little":
        mix.byteswap()
    with (media / "speech.wav").open("xb") as fp, wave.open(fp, "wb") as wav:
        wav.setparams((1, 2, plan["sample_rate"], 0, "NONE", ""))
        wav.writeframes(mix.tobytes())
    timeline._write(folder / "timeline.json", plan)
    if engine == "hyperframes":
        with (folder / "index.html").open("x", encoding="utf-8") as fp:
            fp.write(_hyperframes(plan, files))
    else:
        timeline._write(folder / "files.json", files)
        with (folder / "index.jsx").open("xb") as fp:
            fp.write((TEMPLATES / "timeline.jsx").read_bytes())
