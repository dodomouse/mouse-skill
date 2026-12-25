"""Request local speech recognition only. Preserve missing word timing as missing."""
import json
import re
import secrets

import voice


def form(audio, engine, language):
    boundary = "voice-" + secrets.token_hex(24)
    parts = []
    for name, value in (("model", engine), ("language", language), ("response_format", "verbose_json"),
                        ("timestamp_granularities[]", "segment"), ("timestamp_granularities[]", "word")):
        parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
                      f'{value}\r\n').encode())
    parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="input.wav"\r\n'
                  'Content-Type: audio/wav\r\n\r\n').encode())
    parts.extend((audio, f"\r\n--{boundary}--\r\n".encode()))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def timestamp(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= value <= 86400:
        raise ValueError("Expected a bounded timestamp in seconds")
    return value


def normalize(response, engine, audio_seconds):
    if not isinstance(response, dict):
        raise ValueError("Malformed transcription")
    language, text = response.get("language"), response.get("text")
    if not isinstance(language, str) or not language.strip() or not isinstance(text, str):
        raise ValueError("Invalid transcript language or text")
    duration = timestamp(response.get("duration"))
    if duration <= 0 or duration > audio_seconds + 0.1:
        raise ValueError("Invalid transcript duration")
    result = dict(schema_version=1, engine=engine, language=language, text=text, duration=duration)
    for key, token in (("segments", "text"), ("words", "word")):
        rows = response.get(key, [])
        if not isinstance(rows, list):
            raise ValueError("Invalid transcript rows")
        result[key] = []
        previous = 0
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get(token), str):
                raise ValueError("Malformed transcript cue")
            if key == "words" and (row.get("start") is None or row.get("end") is None):
                continue
            start, end = timestamp(row.get("start")), timestamp(row.get("end"))
            if not previous <= start < end <= duration + 0.001:
                raise ValueError("Invalid transcript timing")
            result[key].append({"start": start, "end": end, token: row[token]})
            previous = start
    return result


def transcribe(source, output, engine, language="zh", port=3900):
    if engine not in voice.LOCAL_STT:
        raise voice.Blocked("explicit_local_stt_required")
    if not re.fullmatch("[a-z]{2}", language):
        raise ValueError("Expected lowercase ISO 639-1 language")
    source = voice.workspace_path(source)
    output = voice.workspace_path(output, new=True)
    if source.suffix.lower() != ".wav" or output.suffix.lower() != ".json":
        raise ValueError("Expected a WAV input and a new JSON output")
    audio = voice.read_input(source, voice.MAX_BYTES)
    seconds = voice.inspect_wav(audio)["seconds"]
    voice.health(port)
    if voice.local_engines(port, "stt") != [engine]:
        raise voice.Blocked("local_stt_not_active")
    body, content_type = form(audio, engine, language)
    data = voice.request(port, body, route="/v1/audio/transcriptions", content_type=content_type)
    result = normalize(json.loads(data), engine, seconds)
    voice.publish_json(output, result)
    return {"status": "ok", "engine": engine, "output": output.as_posix(),
            "segments": len(result["segments"]), "words": len(result["words"])}
