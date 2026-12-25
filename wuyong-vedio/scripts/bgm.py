"""Decode local background audio and apply sample-accurate fades and ducking."""
from array import array

import timeline

BGM_FORMATS = "wav,mp3,flac,mov,ogg"
RAMP = timeline.RATE // 10


def _speech_windows(scenes):
    """Keep the bed ducked when two ramps would overlap in a short pause."""
    windows = []
    for scene in scenes:
        start, end = scene["start_sample"], scene["end_sample"]
        if windows and start - windows[-1][1] < 2 * RAMP:
            windows[-1] = (windows[-1][0], max(windows[-1][1], end))
        else:
            windows.append((start, end))
    return windows


def render_bgm_track(plan: dict) -> array | None:
    bgm = plan.get("bgm")
    if bgm is None:
        return None
    path = bgm["path"]
    if timeline.sha256(path) != bgm["sha256"]:
        raise ValueError("BGM asset digest mismatch")

    from compose import _pcm

    n = plan["total_samples"]
    # Decode beyond the boundary to avoid rounding -t down at a partial frame.
    pcm = _pcm(path, BGM_FORMATS, n + 256)
    if not pcm:
        raise ValueError("BGM decoded to empty audio")
    if len(pcm) < n and not bgm["loop"]:
        raise ValueError("BGM shorter than timeline requires loop=true")

    gain = 0.8 * 10 ** (bgm["gain_db"] / 20)
    duck = 10 ** (bgm["duck_db"] / 20)
    fade_in, fade_out = bgm["fade_in_samples"], bgm["fade_out_samples"]
    windows = iter(_speech_windows(plan["scenes"]))
    active = next(windows, None)
    track = array("i")
    for i in range(n):
        while active and i >= active[1] + RAMP:
            active = next(windows, None)
        level = gain
        if active and i >= active[0] - RAMP:
            distance = max(0, active[0] - i, i - active[1])
            level *= duck + (1 - duck) * distance / RAMP
        fade = i / fade_in if i < fade_in else 1.0
        if n - 1 - i < fade_out:
            fade = min(fade, (n - 1 - i) / fade_out)
        track.append(round(pcm[i % len(pcm)] * level * fade))
    return track
