"""Deterministic local narration mix, picture assembly and delivery checks."""
from array import array
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import bgm
import captions
import qc
import timeline

RATE = 48000
RAMP = RATE // 10
VIDEO_FORMATS = "mov,matroska,avi"


def _ffmpeg(*args, cwd=None):
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-n", "-hide_banner", "-loglevel", "error",
         "-xerror", *args], cwd=cwd, check=True, stdout=subprocess.PIPE, timeout=1200,
    ).stdout


def _input(path, formats):
    return ["-protocol_whitelist", "file", "-format_whitelist", formats, "-i",
            timeline.safe_path(path)]


def _pcm(path, formats, limit, offset=None):
    # Keep original audio aligned to the first VIDEO frame, even for delayed audio.
    filters = "aresample=48000"
    if offset is not None:
        filters = f"asetpts=PTS-STARTPTS+({offset}/1000000)/TB,aresample=48000:async=1:first_pts=0"
    data = _ffmpeg(*_input(path, formats), "-map", "0:a:0", "-af", filters,
                   "-t", str(limit / RATE), "-ac", "1", "-ar", str(RATE),
                   "-f", "s16le", "pipe:1")
    samples = array("h", data)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


def _narration(plan):
    track = array("h", [0]) * plan["total_samples"]
    for scene in plan["scenes"]:
        start, end = scene["start_sample"], scene["end_sample"]
        if not 0 <= start < end <= len(track):
            raise ValueError("Narration window falls outside track")
        length = end - start
        take = _pcm(scene["wav"], "wav", length + 256)
        # Resampling a take separately vs rounding two absolute boundaries.
        if abs(len(take) - length) > 4 or not any(take):
            raise ValueError(f"Inconsistent or silent take: {scene['id']}")
        if len(take) < length:
            take.extend([0] * (length - len(take)))
        aligned = take[:length]
        # A short slice assignment would shrink the entire remaining track.
        if len(aligned) != length:
            raise ValueError("Inexact narration sample count")
        track[start:end] = aligned
    return track


def _mix(plan, speech):
    # Keep all three layers wide until the final limiter.
    track = _background(plan, speech)
    bed = bgm.render_bgm_track(plan)
    if bed is not None:
        for i, sample in enumerate(bed):
            track[i] += sample
        del bed
    for fx in plan.get("sfx", []):
        start, end = fx["start_sample"], fx["end_sample"]
        if not 0 <= start < end <= len(track) or timeline.sha256(fx["path"]) != fx["sha256"]:
            raise ValueError("Stale or out-of-bounds sound effect")
        pcm = _pcm(fx["path"], "wav", end-start+5)
        if not pcm or abs(len(pcm)-(end-start)) > 4:
            raise ValueError("Inconsistent SFX duration")
        gain = .8 * 10 ** (fx["gain_db"] / 20)
        duck = 10 ** (fx["under_voiceover_db"] / 20)
        scenes = iter(plan["scenes"])
        active = next(scenes, None)
        prev = -RAMP
        for j, sample in enumerate(pcm[:end-start], start):
            while active and j >= active["end_sample"]:
                prev = active["end_sample"]
                active = next(scenes, None)
            distance = j - prev
            if active:
                distance = min(distance, max(0, active["start_sample"] - j))
            envelope = duck + (1-duck) * min(distance, RAMP) / RAMP
            track[j] += round(sample * gain * envelope)
    return array("h", (min(31000, max(-31000, s)) for s in track))


def _background(plan, speech):
    """Use a sample-accurate envelope. Adjacent fades meet at the quieter gain."""
    source = plan["source"]
    n = len(speech)
    if not source or not source["has_audio"]:
        return array("i", (round(0.8 * s) for s in speech))

    original = _pcm(source["path"], VIDEO_FORMATS, n, source["audio_offset_us"])
    if not original:
        raise ValueError("Source audio failed to decode")
    if len(original) < n:
        original.extend(array("h", [0]) * (n - len(original)))
    # A 100 ms linear attack precedes each line. Never pump up to full gain
    # between two contiguous lines. Reserve headroom even for full-scale inputs.
    duck = 10 ** (plan["mix"]["duck_db"] / 20)
    result = array("i", (round(0.8 * s) for s in original[:n]))
    previous_end = 0
    scenes = plan["scenes"]
    for i, scene in enumerate(scenes):
        start, end = scene["start_sample"], scene["end_sample"]
        following = scenes[i+1]["start_sample"] if i+1 < len(scenes) else n + 2 * RAMP
        attack = max(start - RAMP, (previous_end + start) // 2 if i else 0)
        release = min(end + RAMP, (end + following) // 2, n)
        for j in range(attack, release):
            distance = max(start - j, j - end, 0)
            gain = duck + (1 - duck) * distance / RAMP
            value = round(0.8 * (speech[j] + gain * original[j]))
            result[j] = value
        previous_end = end
    return result


def _stamp(ms):
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{ms:03}"


def _plain_text(value):
    # Flatten line breaks and neutralize SubRip markup and ASS override blocks.
    text = " ".join(value.split()).translate(str.maketrans(
        {"<": "＜", ">": "＞", "{": "｛", "}": "｝", "\\": "＼", "&": "＆"}))
    if not text or any(ord(c) < 32 for c in text):
        raise ValueError("Invalid display text")
    return text


def _srt_text(value):
    # Preserve up to two non-empty lines (e.g. bilingual subtitles) without blank lines that split cues.
    rows = [_plain_text(row) for row in value.splitlines() if row.strip()]
    if not rows:
        raise ValueError("Invalid display text")
    if len(rows) > 2:
        rows = [rows[0], " ".join(rows[1:])]
    return "\n".join(rows)


def _srt(plan):
    lines = []
    last = 0
    for i, cue in enumerate(plan["cues"], 1):
        start, end = (round(cue[key] / 1000) for key in ("start_us", "end_us"))
        if not last <= start < end <= math.ceil(plan["duration_us"] / 1000):
            raise ValueError("Invalid SRT boundaries")
        last = end
        text = _srt_text(cue["text"])
        lines.append(f"{i}\n{_stamp(start)} --> {_stamp(end)}\n{text}\n\n")
    return "".join(lines).encode("utf-8")


def _chinese_font():
    if not re.search(rb"\bsubtitles\s+V->V", _ffmpeg("-filters")):
        return None
    fonts = shutil.which("fc-list")
    families = set()
    if fonts:
        try:
            listing = subprocess.check_output([fonts, ":lang=zh-cn", "family"], timeout=15)
            families.update(re.split("[,\n]", listing.decode("utf-8", "replace")))
        except (OSError, subprocess.SubprocessError):
            pass
    if sys.platform == "darwin":
        if (Path("/System/Library/Fonts/PingFang.ttc").is_file()
                or Path("/System/Library/AssetsV2").is_dir()):
            # Keep Songti as fallback only when fc-list did not discover PingFang/Heiti.
            pass
        if Path("/System/Library/Fonts/Supplemental/Songti.ttc").is_file():
            families.add("Songti SC")
    if sys.platform == "win32" and Path("C:/Windows/Fonts/msyh.ttc").is_file():
        families.add("Microsoft YaHei")
    for name in ("PingFang SC", "Hiragino Sans GB", "Heiti SC", "Microsoft YaHei",
                 "Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Zen Hei",
                 "SimHei", "Songti SC"):
        if name in families:
            return name
    return None


def _subtitle_filter(plan, preset):
    name = _chinese_font()
    if name:
        multiline = any("\n" in _srt_text(c["text"]) for c in plan["cues"])
        return captions.subtitle_filter(plan["canvas"], name, preset, multiline)
    return None


def _ass_time(cs):
    minutes, rest = divmod(cs, 6000)
    return f"{minutes//60}:{minutes%60:02}:{rest//100:02}.{rest%100:02}"


def _karaoke(plan, font, preset="clean_sans"):
    """Use absolute centisecond boundaries. Only the active token changes color."""
    grid = round(720 * plan["canvas"]["width"] / plan["canvas"]["height"])
    color = captions.COLORS[preset]
    margin = 104 if grid < 720 else 42
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {grid}", "PlayResY: 720",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding",
        f"Style: Default,{font},{max(12,min(36,grid//16))},&H00{color},&H00FFFFFF,&H00161107,&H80161107,"
        f"-1,0,0,0,100,100,0,0,1,2,1,2,20,20,{margin},1",
        "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]
    def emit(start, end, text):
        if start < end:
            lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{text}")

    def safe(text):
        return text.translate(str.maketrans({"{": "｛", "}": "｝", "\\": "＼", "\n": " ", "\r": " "}))

    for cue in plan["cues"]:
        cursor, final = (round(cue[k]/10000) for k in ("start_us", "end_us"))
        if cursor >= final:
            raise ValueError("Caption too short for ASS timing")
        words = cue.get("words", [])
        if not words:
            emit(cursor, final, safe(cue["text"]))
            continue
        # Bound both line length and generated event size for long narration.
        index = 0
        while index < len(words):
            group, size = [], 0
            while index < len(words) and (not group or size + len(words[index]["word"]) <= 32):
                group.append(words[index])
                size += len(words[index]["word"])
                index += 1
            pieces = [safe(w["word"]) for w in group]
            plain = "".join(pieces)
            for j, word in enumerate(group):
                start, end = (round(word[k]/10000) for k in ("start_us", "end_us"))
                emit(cursor, start, plain)
                emit(start, end, "".join(pieces[:j]) + r"{\1c&HC6DF50&}" + pieces[j]
                     + r"{\r}" + "".join(pieces[j+1:]))
                cursor = end
            until = round(words[index]["start_us"]/10000) if index < len(words) else final
            emit(cursor, until, plain)
            cursor = until
    return ("\n".join(lines) + "\n").encode("utf-8")


def _card_file(path, card, width, height):
    """Keep all authored text inside a UTF-8 sidecar, never the filter graph."""
    font = _chinese_font()
    if not font:
        raise ValueError("Data cards require libass and a supported Chinese font")
    title = _plain_text(card["title"])
    points = [_plain_text(p) for p in card["points"]]
    # Virtual design grid. Reserve the lower fifth for the narration captions.
    grid = round(1000 * width / height)
    if grid < 400:
        raise ValueError("Data card is too narrow")
    # Fit long rows and narrow portrait canvases with explicit line breaks,
    # preserving a safe bottom margin for the separate narration track.
    def fit(rows, width_fraction, max_height, max_size):
        for font_size in range(max_size, 0, -1):
            capacity = max(1, int(grid * width_fraction / font_size))
            line_count = max(math.ceil(len(row) / capacity) for row in rows)
            if 1.25 * font_size * line_count <= max_height:
                return font_size, [r"\N".join(row[i:i+capacity] for i in range(0, len(row), capacity))
                                   for row in rows]
        raise ValueError("Card text exceeds its layout budget")

    title_size, titles = fit([title], .78, 155, 88)
    step = min(150, 465 // len(points))
    size, points = fit(points, .70, step - 10, 52)
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {grid}", "PlayResY: 1000",
        "WrapStyle: 2", "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding",
        f"Style: Default,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
        "0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
        "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]

    def label(x, y, text, scale, color):
        position = rf"{{\pos({round(x*grid)},{y})\fs{scale}\1c&H{color}&}}"
        lines.append("Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,," + position + text)

    label(.09, 140, titles[0], title_size, "FFFFFF")
    for i, point in enumerate(points):
        label(.09, 325+i*step, f"{i+1:02}", min(size, grid//36), "C6DF50")
        label(.17, 325+i*step, point, size, "F4ECE4")
    _write(path, ("\n".join(lines) + "\n").encode("utf-8"))


def _shots(plan, folder, inputs, filters):
    w, h = plan["canvas"]["width"], plan["canvas"]["height"]
    fps = "{num}/{den}".format(**plan["fps"])
    count = 0

    def picture(path, video=False):
        nonlocal count
        index = count
        count += 1
        if not video:
            # Match image packet duration even when one frame lasts < 1/25 s.
            inputs.extend(["-framerate", fps])
        inputs.extend(_input(path, VIDEO_FORMATS if video else "png_pipe,jpeg_pipe,webp_pipe"))
        return f"[{index}:v:0]"

    def fit(width, height):
        return (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1")

    for i, scene in enumerate(plan["scenes"]):
        shot = scene.get("shot_type", "still")
        frames = scene["end_frame"] - scene["start_frame"]
        if shot == "stock_video":
            src = picture(scene["image"], video=True)
            offset = scene.get("clip_in_us", 0)
            if type(offset) is not int or offset < 0:
                raise ValueError("Invalid stock clip offset")
            # fps samples the source on the target grid starting at the in-point.
            # Only this video stream is mapped. The stock soundtrack stays muted.
            chain = (f"{src}setpts=PTS-STARTPTS-({offset}/1000000)/TB,"
                     f"fps={fps}:start_time=0,trim=end_frame={frames},{fit(w,h)}")
        elif shot == "ken_burns":
            zoom = scene.get("zoom", 1.12)
            if type(zoom) not in (int, float) or not 1 <= zoom <= 1.5:
                raise ValueError("Invalid zoom")
            # Oversample before the centered cosine ease to limit integer crop jitter.
            scale = 2 if w*h <= 3840*2160 else 1
            z = f"1+{(zoom-1)/2:.8f}*(1-cos(PI*on/{max(1,frames-1)}))"
            chain = (picture(scene["image"]) + f"trim=end_frame=1,{fit(w*scale,h*scale)},"
                     f"format=yuv444p,zoompan=z='{z}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':"
                     f"d={frames}:s={w}x{h}:fps={fps}")
        else:
            if shot == "split_screen":
                for side, path in enumerate([scene["image"], scene["second_image"]]):
                    filters.append(picture(path) + f"trim=end_frame=1,{fit(w//2,h)},"
                                   f"format=yuv444p[side{i}_{side}]")
                chain = f"[side{i}_0][side{i}_1]hstack"
            elif shot == "data_card":
                name = f"card{i}.ass"
                _card_file(folder / name, scene["card"], w, h)
                chain = (f"color=c=0x102536:s={w}x{h}:r={fps},trim=end_frame=1,"
                         f"drawbox=x=iw*0.09:y=ih*0.09:w=iw*0.08:h=ih*0.012:t=fill:"
                         f"color=0x50DFC6,subtitles={name}")
            elif shot == "still":
                chain = picture(scene["image"]) + f"trim=end_frame=1,{fit(w,h)}"
            else:
                raise ValueError("Unsupported shot type")
            chain += f",loop=loop={frames-1}:size=1:start=0"
        transition = plan.get("transition", {})
        if transition.get("kind") == "soft_dip":
            dip = min(transition["frames"], max(0, frames // 3))
            if dip:
                chain += f",fade=t=in:s=0:n={dip},fade=t=out:s={frames-dip}:n={dip}"
        filters.append(f"{chain},setsar=1,format=yuv420p,settb=1/({fps}),setpts=N[s{i}]")
    join = "".join(f"[s{i}]" for i in range(len(plan["scenes"])))
    filters.append(f"{join}concat=n={len(plan['scenes'])}:v=1:a=0,settb=1/({fps}),setpts=N[base]")
    return count, fps


def _clock(plan):
    if not plan["source"]:
        return ["-r", "{num}/{den}".format(**plan["fps"])]
    # Preserve the last packet duration as well as every presentation timestamp.
    tail = rf"setts=duration=if(eq(N\,{plan['total_frames']-1})\,{plan['duration_us']}-PTS\,DURATION)"
    return ["-bsf:v", tail, "-fps_mode", "passthrough", "-enc_time_base:v", "1:1000000",
            "-video_track_timescale", "1000000"]


def _render(plan, folder):
    inputs, filters = [], []
    if plan["source"]:
        inputs = _input(plan["source"]["path"], VIDEO_FORMATS)
        filters.append("[0:v:0]setpts=PTS-STARTPTS[base]")
        count = 1
    else:
        count, _ = _shots(plan, folder, inputs, filters)
    _ffmpeg(*inputs, "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "mix.pcm",
            "-filter_complex_threads", "2", "-filter_complex", ";".join(filters),
            "-map", "[base]", "-map", f"{count}:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
            *_clock(plan), "-c:v", "libx264", "-preset", "fast", "-crf", "14",
            "-threads", "2", "-bf", "0", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "film_clean.mp4", cwd=folder)


def _burn(plan, folder, subtitle):
    clean, film = folder / "film_clean.mp4", folder / "film.mp4"
    clean_pts = _check_video(plan, clean, _streams(clean)[0])
    if not subtitle:
        os.link(clean, film)
        return
    _ffmpeg(*_input(clean, "mov"), "-map", "0:v:0", "-map", "0:a:0", "-vf", subtitle,
            "-map_metadata", "-1", "-map_chapters", "-1", *_clock(plan), "-c:v", "libx264",
            "-preset", "fast", "-crf", "17", "-threads", "2", "-bf", "0", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", "film.mp4", cwd=folder)
    if _check_video(plan, film, _streams(film)[0]) != clean_pts:
        raise ValueError("Caption burn changed presentation timestamps")
    if captions._audio_packets(clean) != captions._audio_packets(film):
        raise ValueError("Caption burn changed the audio packets")


@contextmanager
def _delivery(target):
    """Publish a complete set of sidecars and masters in a single directory rename."""
    if target.exists():
        raise FileExistsError(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp) / "delivery"
        folder.mkdir()
        yield folder
        if timeline.safe_path(target).exists():
            raise FileExistsError(target)
        folder.rename(target)


def _write(path, data):
    with path.open("xb") as output:
        output.write(data)


def _json(path, data):
    _write(path, (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode())


def compose(timeline_path, out_dir, *, caption_style="srt", caption_preset=None):
    plan = timeline.revalidate(timeline_path)
    preset = captions.resolve_preset(caption_preset, plan)
    if caption_style not in ("srt", "ass_karaoke"):
        raise ValueError("Unknown caption style")
    karaoke = "ass_karaoke" in (caption_style, plan.get("caption_style"))
    target = timeline.safe_path(out_dir)
    with _delivery(target) as folder:
        _write(folder / "captions.srt", _srt(plan))
        mix = _mix(plan, _narration(plan))
        if sys.byteorder != "little":
            mix.byteswap()
        work = folder.parent
        _write(work / "mix.pcm", mix.tobytes())
        _render(plan, work)
        clean = folder / "film_clean.mp4"
        (work / clean.name).rename(clean)
        subtitle = _subtitle_filter(plan, preset)
        ass = None
        if karaoke and subtitle and any(c.get("words") for c in plan["cues"]):
            font = _chinese_font()
            ass = _karaoke(plan, font, preset)
            _write(folder / "captions.ass", ass)
            subtitle = "subtitles=captions.ass"
        _burn(plan, folder, subtitle)
        film = folder / "film.mp4"
        report = {"schema_version": 1, "status": "ok" if subtitle else "partial",
                  "clean_video": str(target / clean.name), "clean_sha256": timeline.sha256(clean),
                  "caption_preset": preset,
                  "timeline_path": timeline.safe_path(timeline_path).relative_to(Path.cwd()).as_posix(),
                  "video": str(target / "film.mp4"), "srt": str(target / "captions.srt"),
                  "sha256": timeline.sha256(film), "burned": bool(subtitle),
                  "timeline_sha256": timeline.sha256(timeline_path),
                  "reason": None if subtitle else "Missing libass or verified Chinese font"}
        if ass:
            report.update(caption_style="ass_karaoke", ass=str(target / "captions.ass"),
                          ass_sha256=timeline.sha256(folder / "captions.ass"), font=font)
        elif karaoke and subtitle:
            report.update(caption_style="srt", status="partial", reason="No aligned narration words")
        _json(folder / "receipt.json", report)
        return report


def _probe(path, fields, *args):
    return json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-format_whitelist",
         VIDEO_FORMATS, *args, "-show_entries", fields, "-of", "json", timeline.safe_path(path)],
        timeout=600))


def _video_pts(path):
    frames = _probe(path, "frame=best_effort_timestamp_time", "-select_streams", "v:0",
                    "-read_intervals", f"%+#{timeline.MAX_FRAMES+1}").get("frames", [])
    pts = [round(float(f.get("best_effort_timestamp_time", "nan")) * 1000000) for f in frames]
    if not pts or any(a >= b for a, b in zip(pts, pts[1:])):
        raise ValueError("Missing/non-monotonic video timestamps")
    return pts


def _check_video(plan, file, stream):
    if (stream["width"], stream["height"]) != (plan["canvas"]["width"], plan["canvas"]["height"]):
        raise ValueError("Video dimensions differ from plan")
    actual = _video_pts(file)
    if plan["source"]:
        src = _video_pts(plan["source"]["path"])
        expected = [t - src[0] for t in src]
    else:
        fps = plan["fps"]
        expected = [round(i * 1000000 * fps["den"] / fps["num"])
                    for i in range(plan["total_frames"])]
    if len(expected) != len(actual) or any(abs(a-b) > 2 for a, b in zip(actual, expected)):
        raise ValueError("Video frames or timestamps differ from plan")
    duration = round(float(stream["duration"]) * 1000000)
    if abs(duration - plan["duration_us"]) > 1000:
        raise ValueError("Video duration differs from plan")
    return actual


def _check_audio(plan, file, stream):
    if int(stream["sample_rate"]) != RATE or stream["codec_name"] != "aac":
        raise ValueError("Expected 48 kHz AAC")
    decoded = _probe(file, "frame=best_effort_timestamp,nb_samples", "-select_streams", "a:0",
                     "-read_intervals", f"%+#{plan['total_samples']//1024+4}")
    timebase = stream["time_base"]
    if timebase != "1/48000":
        raise ValueError("Unexpected audio time base")
    cursor = 0
    for frame in decoded.get("frames", []):
        if frame.get("best_effort_timestamp") != cursor or not frame.get("nb_samples"):
            raise ValueError("Discontinuous decoded audio PTS")
        cursor += frame["nb_samples"]
    # AAC-LC priming precedes the presentation timeline; decoding skips it.
    # Last packet padding counts towards decoded PCM but not programme length.
    packets = _probe(file, "packet=pts", "-select_streams", "a:0",
                     "-read_intervals", "%+#1").get("packets")
    if not packets or "pts" not in packets[0]:
        raise ValueError("Missing audio priming metadata")
    priming = max(0, -packets[0]["pts"])
    padding = cursor - plan["total_samples"]
    if not 0 <= padding < 1024:
        raise ValueError("Audio duration differs from plan")
    pcm = _pcm(file, "mov", cursor + 1)
    # Newer FFmpeg decoders trim the last packet to its presentation duration.
    if len(pcm) not in (plan["total_samples"], cursor):
        raise ValueError("Decoded audio length mismatch")
    peak = max(map(abs, pcm))
    rms = math.sqrt(sum(s*s for s in pcm) / len(pcm))
    if peak >= 32767 or rms < 1:
        raise ValueError("Silent or clipped mix")

    # Compare the last active block of *each take* to a reconstruction of the
    # expected mix. Merely checking energy would let background audio mask cuts.
    speech = _narration(plan)
    expected = _mix(plan, speech)
    tails = []
    for scene in plan["scenes"]:
        start, end = scene["start_sample"], scene["end_sample"]
        while end > start:
            left = max(start, end - RATE // 20)
            energy = sum(x*x for x in speech[left:end])
            if energy > (end-left) * 16**2:
                error = sum((x-y)**2 for x, y in zip(expected[left:end], pcm[left:end]))
                if error > 0.25 * energy:
                    raise ValueError(f"Narration tail mismatch: {scene['id']}")
                tails.append({"id": scene["id"], "last_active_block_end": end})
                break
            end = left
        else:
            raise ValueError(f"No measurable voice: {scene['id']}")
    return {"decoded_samples": cursor, "aac_priming_samples": priming,
            "aac_padding_samples": padding, "peak_dbfs": 20 * math.log10(peak/32768),
            "rms_dbfs": 20 * math.log10(rms/32768), "speech_tails": tails}


def _streams(file):
    data = _probe(file, "stream=codec_type,codec_name,width,height,sample_rate,time_base,duration")
    streams = data.get("streams", [])
    if ([s.get("codec_type") for s in streams] != ["video", "audio"]
            or not {"width", "height", "duration"} <= streams[0].keys()
            or not {"sample_rate", "codec_name", "time_base"} <= streams[1].keys()):
        raise ValueError("Expected a single video and audio track with timestamps")
    return streams


def _sidecar(path):
    path = timeline.safe_path(path)
    if not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("Missing or oversized delivery sidecar")
    return path.read_bytes()


def verify(timeline_path, video_path, out_dir):
    plan = timeline.revalidate(timeline_path)
    file = timeline.safe_path(video_path)
    folder = timeline.safe_path(out_dir)
    folder.mkdir(parents=True, exist_ok=False)
    digest = timeline.sha256(file)
    streams = _streams(file)
    timestamps = _check_video(plan, file, streams[0])
    audio = _check_audio(plan, file, streams[1])
    if _sidecar(file.with_name("captions.srt")) != _srt(plan):
        raise ValueError("Unexpected subtitle content or timestamps")
    receipt_path = timeline.safe_path(file.with_name("receipt.json"))
    burned = False
    if receipt_path.exists():
        receipt = json.loads(_sidecar(receipt_path))
        if (not isinstance(receipt, dict) or receipt.get("sha256") != digest
                or receipt.get("timeline_sha256") != timeline.sha256(timeline_path)):
            raise ValueError("Film or timeline digest differs from composition receipt")
        burned = receipt.get("burned") is True
        if "clean_sha256" in receipt or "clean_video" in receipt:
            captions.check_clean(file.parent, receipt)
        if receipt.get("caption_style") == "ass_karaoke":
            path = file.with_name("captions.ass")
            font = receipt.get("font")
            if (not isinstance(font, str) or not re.fullmatch(r"[A-Za-z ]{1,64}", font)
                    or receipt.get("ass_sha256") != timeline.sha256(path)
                    or _sidecar(path) != _karaoke(plan, font, captions.resolve_preset(None, receipt))):
                raise ValueError("Unexpected ASS subtitle content or timestamps")

    stills = []
    for label, index in (("first", 0), ("middle", len(timestamps)//2), ("last", len(timestamps)-1)):
        image = folder / (label + ".jpg")
        frame = _ffmpeg(*_input(file, "mov"), "-map", "0:v:0", "-vf", f"select=eq(n\\,{index})",
                        "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "pipe:1")
        if not frame.startswith(b"\xff\xd8"):
            raise ValueError("Frame extraction failed")
        _write(image, frame)
        stills.append(str(image))
    result = {"schema_version": 1, "status": "ok" if burned else "partial",
              "sha256": digest, "frames": len(timestamps), "stills": stills,
              "burned_per_receipt": burned, "cues": len(plan["cues"]), "audio": audio,
              "visual_and_listening_review": "unverified"}
    result["qc"] = qc.inspect_delivery(file, plan, folder)
    _json(folder / "verification.json", result)
    return result
