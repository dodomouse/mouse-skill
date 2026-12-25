"""Generate short, reproducible Foley and interface sounds without model downloads."""
import math
import re
from pathlib import Path
import struct
import wave

import timeline

RATE = timeline.RATE
# Duration and transient (ms), suggested level, reduction under speech, avoid speech.
PRESETS = {
    "whoosh_fast": (252, 92, -8, -16, True),
    "whoosh_soft": (410, 155, -11, -12, False),
    "ui_pop": (142, 8, -12, -10, False),
    "glass_chime": (860, 6, -12, -14, False),
    "soft_click": (58, 2, -14, -8, False),
    "subtle_riser": (1200, 1080, -10, -16, True),
}


def _samples(preset):
    duration, peak, *_ = PRESETS[preset]
    n, center = duration * 48, peak * 48
    state, low, high = 421, 0., 0.
    data = bytearray(n * 2)
    for i in range(n):
        t = (i - center) / RATE
        x = math.tau * t
        # Raised-cosine attack and release, with a zero crossing at each endpoint.
        distance = abs(i - center) / (center if i < center else n - 1 - center)
        envelope = .5 + .5 * math.cos(math.pi * distance)
        state = (1664525 * state + 1013904223) & 0xffffffff
        noise = state / 2147483648 - 1
        low += .028 * (noise - low)
        high += (.16 if preset == "whoosh_soft" else .42) * (noise - high)
        air = math.tanh(2.7 * (high - low))
        if preset.startswith("whoosh"):
            hz = 260 if preset == "whoosh_soft" else 460
            # A phase-coherent transient at the exact sync sample over filtered air.
            pulse = math.exp(-abs(t)*145)
            value = pulse * math.cos(x * hz) + (1-pulse) * (
                .66 * air + .30 * math.cos(x * hz * (1-1.8*t)))
        elif preset == "ui_pop":
            value = math.cos(x * (830 - 2100*t)) * math.exp(-22 * abs(t))
        elif preset == "glass_chime":
            value = sum(g * math.exp(-decay*abs(t)) * math.cos(x*f) for f, g, decay in
                        ((1046, .55, 4), (2140, .28, 7), (3295, .17, 10)))
        elif preset == "soft_click":
            value = (.7 * math.cos(x*770) + .3 * math.cos(x*1930)) * math.exp(-180*abs(t))
        else:
            value = .54 * air + .46 * math.cos(x * (720 + 270*t))
        struct.pack_into("<h", data, 2*i, round(24000 * envelope * value))
    return data


def synthesize_sfx(preset: str, out_dir: Path | str, *, asset_id: str | None = None,
                   base_assets: Path | str | None = None) -> dict:
    if preset not in PRESETS:
        raise ValueError("Unknown SFX preset")
    folder = timeline.safe_path(out_dir)
    wav_path = folder / (preset + ".wav")
    items = []
    if base_assets is not None:
        base, _ = timeline._load(base_assets)
        timeline._check("assets", base)
        items = base["items"]
        for asset in items:
            if timeline.sha256(timeline._local(asset["path"])) != asset["sha256"]:
                raise ValueError("Base asset digest mismatch")
            timeline._check_rights(asset)
    key = preset if asset_id is None else asset_id
    relative = wav_path.relative_to(Path.cwd()).as_posix()
    if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", key) or len(relative) > 2048:
        raise ValueError("Invalid SFX asset id or path")
    if key in timeline._by_id(items):
        raise ValueError("Duplicate id")
    if len(items) >= 200:
        raise ValueError("Asset ledger is full")
    folder.mkdir(parents=True, exist_ok=False)
    with wav_path.open("xb") as fp, wave.open(fp, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(_samples(preset))
    row = dict(id=key, kind="audio", source="local-sfx", rights_status="verified",
               path=relative, sha256=timeline.sha256(wav_path))
    assets = dict(schema_version=1, items=[*items, row])
    timeline._write(folder / "assets.json", assets)
    duration, peak, gain, duck, avoid = PRESETS[preset]
    return timeline._write(folder / "receipt.json", dict(
        schema_version=1, status="ok", preset=preset, asset_id=key, wav=row["path"],
        sha256=row["sha256"], assets=str(folder / "assets.json"), duration_us=duration*1000,
        sync_offset_us=peak*1000, recommended_gain_db=gain, under_voiceover_db=duck,
        avoid_speech_overlap=avoid))


def _ambient_pad_samples(duration_ms: int) -> bytearray:
    # Exact integer cycles across duration_ms guarantee a zero-click seamless loop.
    n = duration_ms * (RATE // 1000)
    period = n / RATE
    partials = ((110.0, 0.44, 1), (165.0, 0.27, 2), (220.0, 0.17, 1), (330.0, 0.12, 3))
    locked = [(round(freq * period) / period, amp, lfo_cycles) for freq, amp, lfo_cycles in partials]
    data = bytearray(n * 2)
    for i in range(n):
        t = i / RATE
        phase = math.tau * t
        breath = 0.82 + 0.18 * math.cos(math.tau * t / period)
        val = 0.0
        for freq, amp, cyc in locked:
            mod = 0.86 + 0.14 * math.sin(math.tau * cyc * t / period)
            val += amp * mod * math.sin(phase * freq)
        struct.pack_into("<h", data, 2 * i, round(15000 * breath * math.tanh(1.15 * val)))
    return data


def synthesize_ambient_pad(duration_ms: int, out_dir: Path | str, *,
                           asset_id: str = "bgm_ambient_pad",
                           base_assets: Path | str | None = None) -> dict:
    """Synthesize an opt-in, phase-continuous non-melodic ambient bed WAV."""
    if type(duration_ms) is not int or not 1000 <= duration_ms <= 60000 or duration_ms % 1000:
        raise ValueError("Expected integer thousand milliseconds between 1000 and 60000")
    folder = timeline.safe_path(out_dir)
    wav_path = folder / "ambient_pad.wav"
    items = []
    if base_assets is not None:
        base, _ = timeline._load(base_assets)
        timeline._check("assets", base)
        items = base["items"]
        for asset in items:
            if timeline.sha256(timeline._local(asset["path"])) != asset["sha256"]:
                raise ValueError("Base asset digest mismatch")
            timeline._check_rights(asset)
    relative = wav_path.relative_to(Path.cwd()).as_posix()
    if not isinstance(asset_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", asset_id) or len(relative) > 2048:
        raise ValueError("Invalid ambient pad asset id or path")
    if asset_id in timeline._by_id(items):
        raise ValueError("Duplicate id")
    if len(items) >= 200:
        raise ValueError("Asset ledger is full")
    folder.mkdir(parents=True, exist_ok=False)
    with wav_path.open("xb") as fp, wave.open(fp, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(_ambient_pad_samples(duration_ms))
    row = dict(id=asset_id, kind="audio", source="local-sfx", rights_status="verified",
               path=relative, sha256=timeline.sha256(wav_path))
    assets = dict(schema_version=1, items=[*items, row])
    timeline._write(folder / "assets.json", assets)
    return timeline._write(folder / "receipt.json", dict(
        schema_version=1, status="ok", preset="ambient_pad",
        note="procedural_non_melodic_ambient_bed", asset_id=asset_id, wav=row["path"],
        sha256=row["sha256"], assets=str(folder / "assets.json"),
        duration_us=duration_ms * 1000, loop_seamless=True))
