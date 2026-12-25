"""Compile authoring inputs and measured VoiceStudio takes into an exact edit plan."""
from bisect import bisect_left, bisect_right
from fractions import Fraction
from functools import lru_cache
import hashlib
import json
from math import ceil
import os
from pathlib import Path, PureWindowsPath
import subprocess
import unicodedata
import wave

RATE = 48000
US = 1_000_000
MAX_SECONDS = 600
MAX_FRAMES = MAX_SECONDS * 120
MAX_BYTES = 2 << 30
SOURCES = {"openverse", "wikimedia", "internet_archive", "nasa", "pexels", "pixabay", "host-imagegen"}
LOCAL_STT = {"mlx-whisper", "whisperx", "faster-whisper", "pytorch-whisper", "sherpa-onnx-asr",
             "parakeet-mlx", "nemo-parakeet", "moonshine", "funasr", "faster-whisper-isolated"}


def safe_path(path):
    """Accept workspace CLI paths, including absolute paths inside the workspace."""
    root = Path.cwd()
    path = Path(path)
    if ".." in path.parts:
        raise ValueError("Parent directory references are forbidden")
    if path.is_absolute():
        path = path.relative_to(root)
    current = root
    for part in path.parts:
        reserved = getattr(os.path, "isreserved", None)
        if (":" in part or "\\" in part or any(ord(c) < 32 for c in part)
                or (reserved and reserved(part))
                or (os.name == "nt" and not reserved and PureWindowsPath(part).is_reserved())):
            raise ValueError("Unsafe path component")
        current /= part
        if current.is_symlink() or (hasattr(current, "is_junction") and current.is_junction()):
            raise ValueError("Symlink paths are forbidden")
    if not current.resolve().is_relative_to(root):
        raise ValueError("Path escapes the workspace")
    return current


def _local(name):
    if (not isinstance(name, str) or not name or PureWindowsPath(name).anchor
            or any(ord(c) < 32 for c in name) or Path(name).as_posix() != name):
        raise ValueError("Expected a relative workspace path")
    return safe_path(name)


def sha256(path):
    path = safe_path(path)
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError("Expected a nonempty media file up to 2 GiB")
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return data


def _encode(data):
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def _load(path):
    path = safe_path(path)
    if not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("Expected a JSON file up to 8 MiB")
    raw = path.read_bytes()
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        _encode(data)  # reject non-finite numbers and invalid Unicode
    except RecursionError as exc:
        raise ValueError("JSON nesting too deep") from exc
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ValueError("Expected schema_version 1")
    return data, {"path": path.relative_to(Path.cwd()).as_posix(), "sha256": hashlib.sha256(raw).hexdigest()}


def _write(path, data):
    path = safe_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = _encode(data)
    if len(payload) > 8 * 1024 * 1024:
        raise ValueError("Generated JSON exceeds the 8 MiB input budget")
    with safe_path(path).open("xb") as fp:
        fp.write(payload)
    return data


@lru_cache(maxsize=8)
def _validator(name):
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:
        raise ValueError("Timeline validation requires jsonschema >= 4") from exc
    path = Path(__file__).with_name("schemas") / f"{name}.schema.json"
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


def _check(name, data):
    error = next(_validator(name).iter_errors(data), None)
    if error:
        raise ValueError(f"Invalid {name} at {error.json_path}: {error.validator}")


def _by_id(rows):
    index = {row["id"]: row for row in rows}
    if len(index) != len(rows):
        raise ValueError("Duplicate id")
    return index


def _probe(path, formats, *args):
    cmd = ["ffprobe", "-v", "error", "-protocol_whitelist", "file",
           "-format_whitelist", formats, "-of", "json", *args, path]
    return json.loads(subprocess.check_output(cmd, timeout=90, stdin=subprocess.DEVNULL))


def _canvas(stream):
    width, height = stream["width"], stream["height"]
    if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= 32_000_000):
        raise ValueError("Invalid image dimensions")
    return {"width": width, "height": height}


def _video(path, digest):
    """Read presentation times, not DTS or frame estimates based on a nominal rate."""
    formats = "mov,matroska,avi"
    streams = _probe(path, formats, "-show_entries",
                     "stream=codec_type,width,height,start_time,time_base,duration_ts,avg_frame_rate")["streams"]
    video = next(s for s in streams if s["codec_type"] == "video")
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    canvas = _canvas(video)
    fps = Fraction(video["avg_frame_rate"])
    unit = Fraction(video["time_base"])
    if not 1 <= fps <= 120 or int(video.get("duration_ts", 0)) * unit > MAX_SECONDS:
        raise ValueError("Unsupported frame rate or source too long")
    frames = _probe(path, formats, "-select_streams", "v:0", "-read_intervals", f"%+#{MAX_FRAMES + 1}",
                    "-show_entries", "frame=best_effort_timestamp,duration,pkt_duration")["frames"]
    if not 0 < len(frames) <= MAX_FRAMES:
        raise ValueError("Source frame count out of range")
    pts = [f["best_effort_timestamp"] for f in frames]
    if any(b <= a for a, b in zip(pts, pts[1:])):
        raise ValueError("Non-monotonic video PTS")
    start = pts[0] * unit
    offsets = [(p - pts[0]) * unit for p in pts]
    tail = frames[-1]
    duration = int(video.get("duration_ts", 0)) * unit
    # VFR streams with reordered frames may report decode duration shorter
    # than the last presentation timestamp. Keep the final visible frame.
    if duration <= offsets[-1]:
        duration = offsets[-1] + int(tail.get("duration", tail.get("pkt_duration", 0))) * unit
    if not offsets[-1] < duration <= MAX_SECONDS:
        raise ValueError("Cannot establish video end from PTS")
    audio_start = Fraction(audio["start_time"]) if audio and "start_time" in audio else start
    info = dict(path=path.relative_to(Path.cwd()).as_posix(), sha256=digest, has_audio=audio is not None,
                start_us=round(start * US), audio_offset_us=round((audio_start - start) * US),
                duration_us=round(duration * US))
    return info, canvas, fps, offsets, duration


def _asset_kinds(board):
    if board["mode"] == "video_first":
        return {board["source_id"]: "video"}
    used = {}
    for scene in board["scenes"]:
        kind = scene.get("shot_type", "still")
        if kind == "data_card":
            card = scene["card"]
            for line in (card["title"], *card["points"]):
                if not line.strip() or not line.isprintable():
                    raise ValueError("Expected single-line, nonblank card text")
        expected = "video" if kind == "stock_video" else "image"
        for key in scene.get("asset_ids", []):
            if used.setdefault(key, expected) != expected:
                raise ValueError("Cannot reuse a video as an image")
    return used


def _check_rights(item):
    source = item.get("source", "")
    if Path(item["path"]).parts[0].casefold() == ".media-cache" and source not in SOURCES:
        raise ValueError("Downloaded media requires provider evidence")
    if source.strip().casefold() in SOURCES:
        if source not in SOURCES:
            raise ValueError("Noncanonical provider name")
        from asset_registry import validate_record
        validate_record(item)
    if "probe" in item:
        probe = item["probe"]
        if (any(type(probe[k]) is not int for k in ("width", "height", "duration_us"))
                or (item["kind"] == "image") != (probe["duration_us"] == 0)):
            raise ValueError("Invalid asset probe metadata")


def _stock_span(path, digest):
    _, _, fps, pts, duration = _video(path, digest)
    # WebM often stores only millisecond timestamps. For a constant-rate clip
    # 24 frames can measure 999 ms. Only correct a single tick when every
    # frame independently agrees with the nominal presentation grid.
    tick = Fraction(1, 1000)
    nominal = len(pts) / fps
    if (path.suffix.lower() in {".webm", ".mkv"} and 0 < nominal - duration <= tick
            and all(abs(t - i / fps) <= tick for i, t in enumerate(pts))):
        return nominal
    return duration


def _prepare(board, assets):
    _check("storyboard", board)
    _check("assets", assets)
    scene_ids = _by_id(board["scenes"])
    items = _by_id(assets["items"])
    video = board["mode"] == "video_first"
    used = _asset_kinds(board)
    for fx in _by_id(board.get("sfx", [])).values():
        if "scene_id" in fx and fx["scene_id"] not in scene_ids:
            raise ValueError("Unknown SFX scene")
        if any(type(fx.get(k, 0)) is not int for k in ("at_us", "sync_offset_us")):
            raise ValueError("SFX times must be integer microseconds")
        if used.setdefault(fx["asset_id"], "audio") != "audio":
            raise ValueError("Expected an audio asset for SFX")
    if "bgm" in board:
        if used.setdefault(board["bgm"]["asset_id"], "audio") != "audio":
            raise ValueError("Expected an audio asset for BGM")
    if not used.keys() <= items.keys():
        raise ValueError("Missing referenced asset")
    source, offsets, duration = None, [], None
    stock_durations = {}
    fps, canvas = None, None
    for key, item in items.items():
        path = _local(item["path"])
        if sha256(path) != item["sha256"]:
            raise ValueError(f"Asset digest mismatch for {key}")
        _check_rights(item)
        if key not in used:
            continue
        if item["kind"] != used[key]:
            raise ValueError("Incorrect asset kind for mode")
        try:
            if item["kind"] == "audio":
                continue  # Decode once per referenced file when compiling the mix.
            if video:
                source, canvas, fps, offsets, duration = _video(path, item["sha256"])
            elif item["kind"] == "video":
                stock_durations[key] = _stock_span(path, item["sha256"])
            else:
                stream = _probe(path, "png_pipe,jpeg_pipe,webp_pipe", "-show_entries",
                                "stream=width,height")["streams"][0]
                _canvas(stream)
        except (KeyError, IndexError, ZeroDivisionError, StopIteration, TypeError) as exc:
            raise ValueError("Missing media metadata") from exc
    if "fps" in board:
        num, den = board["fps"]["num"], board["fps"]["den"]
        if type(num) is not int or type(den) is not int or (video and Fraction(num, den) != fps):
            raise ValueError("Invalid or mismatched fps")
        fps = Fraction(num, den)
    if "canvas" in board:
        if video and board["canvas"] != canvas:
            raise ValueError("Video-first canvas must match the source")
        canvas = board["canvas"]
    if not 1 <= fps <= 120 or any(type(x) is not int or x % 2 for x in canvas.values()):
        raise ValueError("Expected 1–120 fps and even canvas dimensions")
    _canvas(canvas)
    tts = board["tts"]
    if (not tts["voice"].strip() or any(ord(c) < 32 or c in "/\\" for c in tts["voice"])
            or (tts["model"] == "kittentts" and tts["language"] != "en")):
        raise ValueError("Invalid voice or model language")
    jobs = []
    previous = 0
    for scene in board["scenes"]:
        text = scene["text"]
        if not text.strip() or any(ord(c) < 32 for c in text):
            raise ValueError("Expected nonempty single-line narration")
        job = dict(id=scene["id"], text=text, **tts)
        if "instruct" in scene:
            job["instruct"] = scene["instruct"]
        if "instruct" in job and not job["instruct"].isprintable():
            raise ValueError("Invalid narration instruction")
        if video:
            start, end = scene["window_us"]
            if (type(start) is not int or type(end) is not int
                    or not previous <= start < end <= source["duration_us"]):
                raise ValueError("Overlapping, unordered or out-of-bounds voice window")
            previous = end
            job["window_us"] = [start, end]
        elif type(scene.get("pause_ms", 0)) is not int:
            raise ValueError("Invalid pause_ms")
        elif scene.get("shot_type") == "stock_video":
            offset = scene.get("clip_in_us", 0)
            if type(offset) is not int or Fraction(offset, US) >= stock_durations[scene["asset_ids"][0]]:
                raise ValueError("Invalid stock video clip_in_us")
        jobs.append(job)
    return {"schema_version": 1, "jobs": jobs}, items, source, canvas, fps, offsets, duration, stock_durations


def validate(board, assets, output):
    jobs, *_ = _prepare(_load(board)[0], _load(assets)[0])
    return _write(output, jobs)


def _take_duration(job, take):
    key = job["id"]
    required = {"id", "text_hash", "language", "model", "voice", "speed", "status",
                "wav", "sha256", "sample_count", "rate"}
    if "instruct" in job:
        required.add("instruct")
    if not isinstance(take, dict) or set(take) != required:
        raise ValueError("Malformed take")
    if take["status"] == "needs_rewrite":
        raise ValueError(f"needs_rewrite: {key}")
    if (take["status"] != "ok" or type(take["speed"]) not in (int, float)
            or any(take[k] != job[k] for k in ("id", "language", "model", "voice", "speed"))
            or take.get("instruct") != job.get("instruct")
            or take["text_hash"] != hashlib.sha256(job["text"].encode()).hexdigest()):
        raise ValueError(f"Take does not match job {key}")
    path = _local(take["wav"])
    if path.suffix.lower() != ".wav" or sha256(path) != take["sha256"]:
        raise ValueError(f"WAV digest mismatch for {key}")
    try:
        with wave.open(str(path), "rb") as wav:
            n, rate = wav.getnframes(), wav.getframerate()
            if (type(take["sample_count"]) is not int or type(take["rate"]) is not int
                    or (n, rate) != (take["sample_count"], take["rate"]) or not 8000 <= rate <= 192000
                    or not 0 < n <= MAX_SECONDS * rate or wav.getnchannels() not in (1, 2)):
                raise ValueError(f"WAV measurements do not match {key}")
            wav.setpos(n - 1)
            if len(wav.readframes(1)) != wav.getnchannels() * wav.getsampwidth():
                raise ValueError(f"Truncated WAV for {key}")
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"Invalid WAV for {key}") from exc
    return Fraction(n, rate)


def _transcript(data):
    # ASR evidence describes the supplied original. Never replace spoken-text
    # captions with estimated word timings from another recording.
    if (set(data) != {"schema_version", "engine", "language", "duration", "text", "segments", "words"}
            or not all(isinstance(data[k], str) for k in ("engine", "language", "text"))
            or data["engine"] not in LOCAL_STT or not data["language"].strip()
            or type(data["duration"]) not in (int, float) or not 0 < data["duration"] <= MAX_SECONDS):
        raise ValueError("Invalid transcript metadata")
    for key, token in (("segments", "text"), ("words", "word")):
        rows = data[key]
        if not isinstance(rows, list) or len(rows) > (10000 if key == "segments" else 100000):
            raise ValueError(f"Invalid transcript {key}")
        previous = 0
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {"start", "end", token}
                    or not isinstance(row[token], str)
                    or any(type(row[t]) not in (int, float) for t in ("start", "end"))
                    or not previous <= row["start"] < row["end"] <= data["duration"] + 0.001):
                raise ValueError(f"Invalid transcript timing in {key}")
            previous = row["start"]
    return [(Fraction(str(row["start"])), Fraction(str(row["end"]))) for row in data["segments"]]


def _visual(scene, items, stock_durations, span):
    ids = scene.get("asset_ids", [])
    visual = {"image": items[ids[0]]["path"] if ids else None}
    if "shot_type" not in scene:
        return visual  # Preserve v1 manifests, including video-first source shots.
    kind = visual["shot_type"] = scene["shot_type"]
    if kind == "ken_burns":
        visual["zoom"] = scene.get("zoom", 1.12)
    elif kind == "stock_video":
        offset = visual["clip_in_us"] = scene.get("clip_in_us", 0)
        if Fraction(offset, US) + span > stock_durations[ids[0]]:
            raise ValueError(f"Stock video too short for shot {scene['id']}")
    elif kind == "split_screen":
        visual["second_image"] = items[ids[1]]["path"]
    elif kind == "data_card":
        visual["card"] = scene["card"]
    return visual


def _word_refs(path, inputs, jobs):
    manifest, inputs["narration_words"] = _load(path)
    if (set(manifest) != {"schema_version", "takes_sha256", "items"}
            or manifest["takes_sha256"] != inputs["takes"]["sha256"]
            or not isinstance(manifest["items"], list)
            or not 1 <= len(manifest["items"]) <= len(jobs)):
        raise ValueError("Invalid narration words manifest or stale takes")
    rows = manifest["items"]
    fields = {"id", "wav_sha256", "transcript", "transcript_sha256"}
    if any(not isinstance(r, dict) or set(r) != fields or not isinstance(r["id"], str) for r in rows):
        raise ValueError("Invalid narration word reference")
    refs = _by_id(rows)
    if not refs.keys() <= {job["id"] for job in jobs}:
        raise ValueError("Unknown narration take")
    return refs


def _spoken(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold()
                   if not c.isspace() and not unicodedata.category(c).startswith("P"))


def _original_words(text, words):
    """Partition by normalized token lengths, never guess inside a ligature."""
    offsets = []
    for i, char in enumerate(text):
        offsets.extend([i] * len(_spoken(char)))
    cursor, cuts = 0, [0]
    for row in words:
        token = _spoken(row["word"])
        if not token or cursor + len(token) > len(offsets):
            return None
        cursor += len(token)
        if cursor < len(offsets) and offsets[cursor] == offsets[cursor - 1]:
            return None
        end = offsets[cursor] if cursor < len(offsets) else len(text)
        if _spoken(text[cuts[-1]:end]) != token:
            return None
        cuts.append(end)
    if cursor != len(offsets):
        return None
    return [dict(row, word=text[a:b]) for row, a, b in zip(words, cuts, cuts[1:])]


def _cue_words(cue, ref, take, start, length, inputs):
    # Only per-take ASR is eligible. Source transcript segment indices above
    # are editorial evidence, never a substitute for the narrator's timing.
    data, digest = _load(_local(ref["transcript"]))
    if (digest["sha256"] != ref["transcript_sha256"] or ref["wav_sha256"] != take["sha256"]
            or digest["sha256"] == inputs.get("transcript", {}).get("sha256")):
        raise ValueError("Stale or mismatched narration audio / transcript")
    _transcript(data)
    words = []
    boundary = cue["start_us"]
    for row in data["words"]:
        left, right = Fraction(str(row["start"])), Fraction(str(row["end"]))
        begin, end = round((start + left) * US), round((start + right) * US)
        if right > length or not boundary <= begin < end <= cue["end_us"]:
            raise ValueError("Overlapping or out-of-bounds narration words")
        boundary = end
        words.append(dict(word=row["word"], start_us=begin, end_us=end))
    spoken = _spoken(cue["text"])
    if (words and spoken and all(w["word"].strip() and w["word"].isprintable() for w in words)
            and _spoken("".join(w["word"] for w in words)) == spoken == _spoken(data["text"])):
        original = _original_words(cue["text"], words)
        if original:
            cue["words"] = original


def _sfx_length(path):
    try:
        with wave.open(str(path), "rb") as wav:
            rate, n = wav.getframerate(), wav.getnframes()
            if (wav.getnchannels() not in (1, 2) or wav.getsampwidth() not in (1, 2, 3, 4)
                    or not 8000 <= rate <= 192000 or not 0 < n <= MAX_SECONDS * rate):
                raise ValueError("Invalid SFX WAV format or duration")
            wav.setpos(n - 1)
            if len(wav.readframes(1)) != wav.getnchannels() * wav.getsampwidth():
                raise ValueError("Truncated SFX")
    except (EOFError, wave.Error) as exc:
        raise ValueError("Invalid SFX WAV") from exc
    return round(Fraction(n * RATE, rate))


def _effects(rows, items, plan):
    anchors = _by_id(plan["cues"])
    lengths, result = {}, []
    for row in rows:
        key = row["asset_id"]
        asset = items[key]
        if key not in lengths:
            lengths[key] = _sfx_length(_local(asset["path"]))
        event = row.get("at_us")
        if event is None:
            event = anchors[row["scene_id"]][row["anchor"] + "_us"]
        offset = row.get("sync_offset_us", 0)
        start = round(Fraction((event - offset) * RATE, US))
        end = start + lengths[key]
        if (event < offset or event >= plan["duration_us"] or end > plan["total_samples"]
                or round(Fraction(offset * RATE, US)) >= lengths[key]):
            raise ValueError(f"SFX outside timeline or invalid sync offset: {row['id']}")
        allow = row.get("allow_speech_overlap", True)
        if not allow and any(start < s["end_sample"] and s["start_sample"] < end
                             for s in plan["scenes"]):
            raise ValueError(f"SFX speech overlap: {row['id']}")
        result.append(dict(id=row["id"], asset_id=key, path=asset["path"], sha256=asset["sha256"],
                           event_us=event, sync_offset_us=offset, start_sample=start, end_sample=end,
                           gain_db=row.get("gain_db", -6), under_voiceover_db=row.get("under_voiceover_db", -12),
                           allow_speech_overlap=allow))
    return result


def _audio_samples(path):
    if path.suffix.lower() == ".wav":
        return _sfx_length(path)
    streams = _probe(path, "wav,mp3,flac,mov,ogg", "-show_entries",
                     "stream=codec_type,sample_rate,duration").get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not audio or "duration" not in audio or "sample_rate" not in audio:
        raise ValueError("Missing BGM audio duration metadata")
    rate = int(audio["sample_rate"])
    seconds = Fraction(str(audio["duration"]))
    if not 8000 <= rate <= 192000 or not 0 < seconds <= MAX_SECONDS:
        raise ValueError("Invalid BGM sample rate or duration")
    return round(seconds * RATE)


def _bgm(spec, items, plan):
    key = spec["asset_id"]
    asset = items[key]
    samples = _audio_samples(_local(asset["path"]))
    loop = spec.get("loop", False)
    if not loop and samples < plan["total_samples"]:
        raise ValueError(f"BGM shorter than timeline requires loop=true: {key}")
    fade_in = round(Fraction(spec.get("fade_in_ms", 800) * RATE, 1000))
    fade_out = round(Fraction(spec.get("fade_out_ms", 1500) * RATE, 1000))
    return dict(asset_id=key, path=asset["path"], sha256=asset["sha256"],
                gain_db=spec.get("gain_db", -18), duck_db=spec.get("duck_db", -10),
                fade_in_samples=fade_in, fade_out_samples=fade_out, loop=loop)


def _compile(board, assets, takes, transcript, narration_words):
    inputs = {}
    board, inputs["storyboard"] = _load(board)
    assets, inputs["assets"] = _load(assets)
    takes, inputs["takes"] = _load(takes)
    jobs, items, source, canvas, fps, pts, duration, stock_durations = _prepare(board, assets)
    if transcript is not None:
        evidence, inputs["transcript"] = _load(transcript)
        segments = _transcript(evidence)
    if (set(takes) != {"schema_version", "jobs_sha256", "takes"}
            or takes["jobs_sha256"] != hashlib.sha256(_encode(jobs)).hexdigest()
            or not isinstance(takes["takes"], list) or len(takes["takes"]) != len(jobs["jobs"])):
        raise ValueError("Missing takes or jobs digest mismatch")
    word_refs = _word_refs(narration_words, inputs, jobs["jobs"]) if narration_words is not None else {}
    clips, cues = [], []
    cursor = Fraction(0)
    frame = 0
    for index, (scene, job, take) in enumerate(zip(board["scenes"], jobs["jobs"], takes["takes"])):
        length = _take_duration(job, take)
        if source:
            left, right = (Fraction(t, US) for t in job["window_us"])
            start, end = left, left + length
            if end > right or end > duration:
                raise ValueError(f"needs_rewrite: {job['id']} exceeds window")
            first = bisect_right(pts, left) - 1
            frame = bisect_left(pts, right)
        else:
            start, end = cursor, cursor + length
            cursor = end + Fraction(scene.get("pause_ms", 0), 1000)
            first = frame
            # Quantize each absolute boundary once. Ceil only the final one.
            frame = (ceil if index + 1 == len(board["scenes"]) else round)(cursor * fps)
        if frame <= first or length < Fraction(1, 1000):
            raise ValueError("Scene too short to represent on timeline")
        visual = _visual(scene, items, stock_durations, (frame - first) / fps)
        clips.append(dict(id=job["id"], **visual, wav=take["wav"], sha256=take["sha256"],
                          start_sample=round(start * RATE), end_sample=round(end * RATE),
                          start_frame=first, end_frame=frame))
        if transcript is not None:
            clips[-1]["transcript_segments"] = [
                i for i, (left, right) in enumerate(segments) if right > start and left < end
            ]
        caption = scene.get("caption_text")
        if caption is not None and (not isinstance(caption, str) or not caption.strip()
                                    or any(ord(c) < 32 and c not in "\t\n\r" for c in caption)):
            raise ValueError("Invalid scene caption_text")
        cues.append(dict(id=job["id"], text=caption if caption is not None else scene["text"],
                         start_us=round(start * US), end_us=round(end * US)))
        if job["id"] in word_refs:
            _cue_words(cues[-1], word_refs[job["id"]], take, start, length, inputs)
    if source is None:
        duration = frame / fps
    if duration > MAX_SECONDS:
        raise ValueError("Timeline exceeds 600 seconds")
    result = dict(schema_version=1, mode=board["mode"], canvas=canvas,
                  fps={"num": fps.numerator, "den": fps.denominator}, sample_rate=RATE,
                  total_samples=round(duration * RATE), total_frames=len(pts) if source else frame,
                  duration_us=round(duration * US), source=source, scenes=clips, cues=cues,
                  mix={"duck_db": -14}, inputs=inputs)
    for key in ("motion_preset", "caption_style", "caption_preset"):
        if key in board:
            result[key] = board[key]
    if "transition" in board:
        result["transition"] = dict(kind=board["transition"]["kind"],
                                    frames=board["transition"].get("frames", 6))
    if "bgm" in board:
        result["bgm"] = _bgm(board["bgm"], items, result)
    if "sfx" in board:
        result["sfx"] = _effects(board["sfx"], items, result)
    _check("timeline", result)
    return result


def plan(board, assets, takes, output, transcript=None, narration_words=None):
    return _write(output, _compile(board, assets, takes, transcript, narration_words))


def revalidate(timeline_path):
    """Always render a freshly computed plan. A manifest alone is not trusted."""
    document, _ = _load(timeline_path)
    _check("timeline", document)
    refs = {name: _local(item["path"]) for name, item in document["inputs"].items()}
    current = _compile(refs["storyboard"], refs["assets"], refs["takes"],
                       refs.get("transcript"), refs.get("narration_words"))
    if current != document:
        raise ValueError("Timeline or input digest changed. Regenerate the plan.")
    return current
