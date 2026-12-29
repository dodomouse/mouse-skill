"""Import a human-reviewed local effect. Never run a model or fetch assets."""
from fractions import Fraction
from pathlib import Path
import subprocess
import tempfile
import wave

import shot_plugins
import timeline

_MMAUDIO = "https://github.com/hkchengrex/MMAudio/tree/974010a026c731054592d8f777218bd9d85a6c24"
_NC = "MMAudio weights CC BY-NC 4.0; noncommercial use only"
_PCM = {"pcm_u8", "pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_f32le", "pcm_f64le"}


def _decode(src, dest):
    fmt = src.suffix.lower().lstrip(".")
    if fmt not in ("flac", "wav"):
        raise ValueError("Expected a local FLAC or WAV effect")
    try:
        info = timeline._probe(src, fmt, "-show_entries",
                               "stream=codec_type,codec_name,sample_rate,channels,time_base,duration_ts")
        stream, = info["streams"]
        rate = int(stream["sample_rate"])
        duration = int(stream["duration_ts"]) * Fraction(stream["time_base"])
        if (stream["codec_type"] != "audio" or stream["channels"] not in (1, 2)
                or stream["codec_name"] not in ({"flac"} if fmt == "flac" else _PCM)
                or not 8000 <= rate <= 192000 or not 0 < duration <= timeline.MAX_SECONDS):
            raise ValueError("Unexpected audio stream")
    except (KeyError, TypeError, ValueError, ZeroDivisionError, subprocess.SubprocessError) as exc:
        raise ValueError("Expected one bounded PCM WAV or FLAC audio stream") from exc

    # Bound the decoded sample count independently of container timestamps. Decode
    # one sample beyond the budget so a long input cannot silently become a trim.
    limit = timeline.MAX_SECONDS * timeline.RATE
    subprocess.run([
        "ffmpeg", "-nostdin", "-n", "-v", "error", "-xerror",
        "-protocol_whitelist", "file", "-format_whitelist", fmt, "-i", src,
        "-map", "0:a:0", "-map_metadata", "-1", "-ac", "1", "-ar", str(timeline.RATE),
        "-af", f"aresample={timeline.RATE},atrim=end_sample={limit + 1}",
        "-c:a", "pcm_s16le", "-f", "wav", dest,
    ], check=True, timeout=120)
    samples = timeline._sfx_length(dest)
    if abs(samples - duration * timeline.RATE) > 1:
        raise ValueError("Decoded effect duration differs from the source")
    with wave.open(str(dest), "rb") as wav:
        if wav.getparams()[:3] != (1, 2, timeline.RATE) or not any(
                any(chunk) for chunk in iter(lambda: wav.readframes(32768), b"")):
            raise ValueError("Expected a non-silent mono PCM16 effect")
    return samples


def import_foley(input_file, out_dir, *, asset_id, source, license_text, attribution,
                 rights_confirmed=False, no_music_or_voice_confirmed=False,
                 noncommercial_confirmed=False, base_assets=None):
    if source not in ("local", "mmaudio"):
        raise ValueError("Declare the effect source: local or mmaudio")
    if rights_confirmed is not True or no_music_or_voice_confirmed is not True:
        raise ValueError("Confirm rights and listen for music or voice before import")
    if source == "mmaudio" and noncommercial_confirmed is not True:
        raise ValueError("MMAudio requires explicit noncommercial confirmation")
    if not all(isinstance(s, str) and s.strip() and s.isprintable() for s in (license_text, attribution)):
        raise ValueError("Provide an explicit license and attribution")
    src, target = timeline.safe_path(input_file), timeline.safe_path(out_dir)
    origin, folder = (p.relative_to(Path.cwd()) for p in (src, target))
    if any(p.parts and p.parts[0].casefold() == ".media-cache" for p in (origin, folder)):
        raise ValueError("Downloaded assets require provider evidence")
    digest = timeline.sha256(src)
    items = shot_plugins._base_assets(target, asset_id, base_assets)
    if len(items) >= 200:
        raise ValueError("Asset ledger is full")
    row = dict(id=asset_id, kind="audio", source="user-licensed", rights_status="verified",
               path=(folder / "foley.wav").as_posix(), attribution=attribution,
               license=license_text, modifications="Converted to mono PCM16 WAV at 48000 Hz")
    if source == "mmaudio":
        row.update(source_url=_MMAUDIO, license=f"{_NC}; {license_text}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".foley-") as tmp:
        stage = Path(tmp) / "output"
        stage.mkdir()
        wav = stage / "foley.wav"
        samples = _decode(src, wav)
        if timeline.sha256(src) != digest:
            raise ValueError("Source changed during conversion")
        row["sha256"] = timeline.sha256(wav)
        ledger = dict(schema_version=1, items=[*items, row])
        timeline._check("assets", ledger)
        timeline._write(stage / "assets.json", ledger)
        receipt = dict(schema_version=1, status="ok", source=source, source_path=origin.as_posix(),
                       source_sha256=digest, asset_id=asset_id, license=row["license"],
                       attribution=attribution, rights_confirmed=True, no_music_or_voice_confirmed=True,
                       noncommercial_confirmed=noncommercial_confirmed, review_basis="user_declaration",
                       wav=row["path"], sha256=row["sha256"], rate=timeline.RATE, sample_count=samples,
                       duration_us=round(Fraction(samples * timeline.US, timeline.RATE)),
                       assets=(folder / "assets.json").as_posix(), receipt=(folder / "receipt.json").as_posix())
        timeline._write(stage / "receipt.json", receipt)
        if timeline.safe_path(target).exists():
            raise FileExistsError(target)
        stage.rename(target)
    return receipt
