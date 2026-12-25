"""Bind local, per-take ASR transcripts to the narration WAVs used by video plan."""
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import wave

from batch import unique_keys
import transcribe
import voice


TAKE_FIELDS = {"id", "text_hash", "language", "model", "voice", "speed", "status",
               "wav", "sha256", "sample_count", "rate"}


def _load(path):
    raw = voice.read_input(path, 8 * 1024 * 1024)
    record = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
    if (not isinstance(record, dict) or type(record.get("schema_version")) is not int
            or record["schema_version"] != 1):
        raise ValueError("Expected schema_version 1")
    return record, hashlib.sha256(raw).hexdigest()


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value)


def _verify_audio(take):
    name = take["wav"]
    if (not isinstance(name, str) or not name.endswith(".wav") or Path(name).is_absolute()
            or Path(name).as_posix() != name):
        raise ValueError("Expected a relative WAV path")
    try:
        info = voice.inspect_wav(voice.read_input(name, voice.MAX_BYTES))
    except (wave.Error, EOFError) as exc:
        raise ValueError("Malformed WAV") from exc
    if (info["sha256"] != take["sha256"] or info["sample_count"] != take["sample_count"]
            or info["sample_rate"] != take["rate"] or info["channels"] not in (1, 2)):
        raise ValueError(f"WAV digest or measurements differ for {take['id']}")


def _preflight(record):
    takes = record.get("takes")
    if (set(record) != {"schema_version", "jobs_sha256", "takes"}
            or not _digest(record["jobs_sha256"]) or not isinstance(takes, list)
            or not 1 <= len(takes) <= 1000):
        raise ValueError("Malformed takes manifest")
    ids = set()
    for take in takes:
        if not isinstance(take, dict) or set(take) not in (TAKE_FIELDS, TAKE_FIELDS | {"instruct"}):
            raise ValueError("Unexpected take fields")
        key = take["id"]
        if not isinstance(key, str) or not re.fullmatch("[A-Za-z0-9_-]{1,64}", key) or key in ids:
            raise ValueError("Expected unique take IDs")
        ids.add(key)
        if take["status"] == "needs_rewrite":
            raise ValueError(f"needs_rewrite: {key}")
        count, rate = take["sample_count"], take["rate"]
        if (take["status"] != "ok" or not _digest(take["text_hash"]) or not _digest(take["sha256"])
                or type(rate) is not int or type(count) is not int or not 8000 <= rate <= 192000
                or not 0 < count <= 600 * rate or not isinstance(take["language"], str)
                or ("instruct" in take and not isinstance(take["instruct"], str))):
            raise ValueError(f"Invalid take metadata for {key}")
        # Only a text digest is present. The video planner checks it against the script.
        voice.validate_speech("x", take["model"], take["language"], take["voice"], take["speed"],
                              instruct=take.get("instruct"))
    for take in takes:
        _verify_audio(take)
    return takes


def _has_timing(data, engine, take):
    length = Fraction(take["sample_count"], take["rate"])
    if (transcribe.normalize(data, engine, float(length)) != data or data["duration"] > 600
            or len(data["segments"]) > 10000 or len(data["words"]) > 100000):
        raise ValueError("Invalid narration transcript")
    previous_end = 0
    for word in data["words"]:
        start, end = Fraction(str(word["start"])), Fraction(str(word["end"]))
        if (not previous_end <= start < end <= length or end - start < Fraction(1, 1000000)
                or not word["word"].strip() or not word["word"].isprintable()):
            raise ValueError(f"Invalid, overlapping or out-of-bounds words for {take['id']}")
        previous_end = end
    return bool(data["words"])


def align_takes(takes_path, out_dir, engine, language="zh", port=3900):
    if engine not in voice.LOCAL_STT:
        raise voice.Blocked("explicit_local_stt_required")
    if not isinstance(language, str) or not re.fullmatch("[a-z]{2}", language):
        raise ValueError("Expected lowercase ISO 639-1 language")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid TCP port")
    if Path(out_dir).is_absolute():
        raise ValueError("Expected a relative output directory")
    target = voice.workspace_path(out_dir, new=True)
    record, takes_sha256 = _load(takes_path)
    takes = _preflight(record)
    target.mkdir(parents=True)
    items, fallback = [], []
    for index, take in enumerate(takes, 1):
        path = target / f"take-{index:04d}.transcript.json"
        transcribe.transcribe(take["wav"], path, engine, language, port)
        _verify_audio(take)
        data, digest = _load(path)
        if _has_timing(data, engine, take):
            items.append(dict(id=take["id"], wav_sha256=take["sha256"],
                              transcript=path.as_posix(), transcript_sha256=digest))
        else:
            fallback.append(take["id"])
    if _load(takes_path)[1] != takes_sha256:
        raise ValueError("Takes manifest changed during transcription")
    output = target / "words.json"
    voice.publish_json(output, dict(schema_version=1, takes_sha256=takes_sha256, items=items))
    result = dict(status="ok", output=output.as_posix(), engine=engine, count=len(takes),
                  word_timed_count=len(items), sentence_fallback_count=len(fallback),
                  fallback_sentence_ids=fallback)
    if not items:
        result["note"] = "No word timings. Omit --narration-words and use sentence captions."
    return result
