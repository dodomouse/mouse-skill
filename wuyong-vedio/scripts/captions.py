"""Local subtitle presets and caption-only exports from a verified clean master."""
import errno
import os
from pathlib import Path
import re
import shutil

import timeline


PRESETS = ("clean_sans", "cinema", "warm_gold", "tech_cyan")
# libass colours are BGR. Only these constants and allowlisted fonts enter the filter.
COLORS = dict(clean_sans="FFFFFF", cinema="F6F8FC", warm_gold="7BD5FF", tech_cyan="FFE66B")


def resolve_preset(value, defaults):
    preset = defaults.get("caption_preset", "clean_sans") if value is None else value
    if preset not in PRESETS:
        raise ValueError("Unknown caption preset")
    return preset


def subtitle_filter(canvas, font, preset, multiline):
    if not re.fullmatch(r"[A-Za-z ]{1,64}", font) or preset not in PRESETS:
        raise ValueError("Invalid subtitle font or preset")
    portrait = canvas["height"] > canvas["width"]
    margin = 40 if portrait else (10 if multiline else 14)
    size = (10 if multiline else 12) if portrait else (11 if multiline else 14)
    if preset == "cinema":
        size += 1
    weight = -1 if preset in ("tech_cyan", "warm_gold") else 0
    return (f"subtitles=captions.srt:force_style='FontName={font},FontSize={size},"
            f"PrimaryColour=&H00{COLORS[preset]},Bold={weight},OutlineColour=&H80100C06,"
            f"Outline=1.2,Shadow=0.5,MarginV={margin},Alignment=2,WrapStyle=0'")


def check_clean(folder, receipt):
    clean = timeline.safe_path(folder / "film_clean.mp4")
    if not receipt.get("clean_sha256") or timeline.sha256(clean) != receipt["clean_sha256"]:
        raise ValueError("Missing clean master or clean SHA-256 mismatch")
    return clean


def _display(row, lang):
    if "text" in row:
        if lang == "both":
            return row["text"]
        lines = [line.strip() for line in row["text"].splitlines()]
        if len(lines) != 2 or not all(lines):
            raise ValueError(f"Missing bilingual text for {row['id']} ({lang})")
        return lines[0 if lang == "zh" else 1]
    if lang != "both" and lang not in row:
        raise ValueError(f"Missing {lang} caption for {row['id']}")
    # A field is one language, even when it contains authored line wraps.
    return "\n".join(" ".join(row[k].split()) for k in ("zh", "en")
                     if k in row and lang in ("both", k))


def _captions(plan, patch_path, lang):
    if lang not in ("both", "zh", "en"):
        raise ValueError("Expected both, zh or en")
    replacements = {}
    if patch_path is not None:
        patch, _ = timeline._load(patch_path)
        timeline._check("captions_patch", patch)
        replacements = timeline._by_id(patch["cues"])
        if replacements.keys() - timeline._by_id(plan["cues"]).keys():
            raise ValueError("Unknown caption cue id")
    cues = []
    for original in plan["cues"]:
        row = replacements.get(original["id"], original)
        text = _display(row, lang)
        cue = dict(original, text=text)
        if text != original["text"]:
            cue.pop("words", None)
        cues.append(cue)
    return dict(plan, cues=cues)


def _audio_packets(path):
    from compose import _probe, _streams

    audio = _streams(path)[1]
    if (audio["codec_name"], audio["sample_rate"], audio["time_base"]) != ("aac", "48000", "1/48000"):
        raise ValueError("Expected 48 kHz AAC in clean master and export")
    packets = _probe(path, "packet=pts,size,data_hash", "-select_streams", "a:0",
                     "-show_data_hash", "sha256").get("packets")
    if not packets or any(not p.get("data_hash") for p in packets):
        raise ValueError("Missing AAC packet hashes")
    return packets


def reburn_captions(delivery_dir, out_dir, *, timeline_path=None, captions_patch=None,
                    lang="both", caption_preset=None) -> dict:
    """Reuse only the clean picture and AAC. Never modify the source delivery or plan."""
    import compose

    source = timeline.safe_path(delivery_dir)
    target = timeline.safe_path(out_dir)
    if target.is_relative_to(source):
        raise ValueError("New delivery must be outside the source directory")
    receipt, _ = timeline._load(source / "receipt.json")
    clean = check_clean(source, receipt)
    path = (timeline._local(receipt.get("timeline_path")) if timeline_path is None
            else timeline.safe_path(timeline_path))
    if timeline.sha256(path) != receipt.get("timeline_sha256"):
        raise ValueError("Timeline digest mismatch")
    original = timeline.revalidate(path)
    plan = _captions(original, captions_patch, lang)
    preset = resolve_preset(caption_preset, receipt)
    srt = compose._srt(plan)
    with compose._delivery(target) as folder:
        try:
            os.link(clean, folder / clean.name)
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
            shutil.copyfile(clean, folder / clean.name)
            if timeline.sha256(folder / clean.name) != receipt["clean_sha256"]:
                raise ValueError("Clean master changed during copy")
        compose._write(folder / "captions.srt", srt)
        subtitle = compose._subtitle_filter(plan, preset)
        compose._burn(plan, folder, subtitle)
        film = folder / "film.mp4"
        if _audio_packets(clean) != _audio_packets(film):
            raise ValueError("Reburn changed the audio packets")
        if compose._sidecar(folder / "captions.srt") != srt:
            raise ValueError("Unexpected subtitle content or timestamps")
        result = dict(schema_version=1, status="ok" if subtitle else "partial", burned=bool(subtitle),
                      reason=None if subtitle else "Missing libass or verified Chinese font",
                      lang=lang, caption_preset=preset, video=str(target / film.name),
                      sha256=timeline.sha256(film), srt=str(target / "captions.srt"),
                      srt_sha256=timeline.sha256(folder / "captions.srt"),
                      clean_video=str(target / clean.name), clean_sha256=receipt["clean_sha256"],
                      timeline_path=path.relative_to(Path.cwd()).as_posix(),
                      timeline_sha256=receipt["timeline_sha256"], audio_copy_verified=True)
        compose._json(folder / "reburn_receipt.json", result)
    return result
