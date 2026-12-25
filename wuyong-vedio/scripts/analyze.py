"""Local evidence collection for the host's visual and narrative review."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile


# zhenbai123/GPT-code-video-skills @ ef323efe68a14e215307f067cc45782fcab9a279
PROBE_SHA256 = "1b432c09b8c03dd0d934ec5bde5ada914428d3a6e0f785b97bb7dddec4a72158"


def checked_probe():
    home = Path(os.environ.get("MOUSE_MEDIA_HOME", "~/.local/share/mouse-skill/media")).expanduser()
    probe = home / "GPT-code-video-skills/scripts/reverse_video_probe.py"
    if not probe.is_file() or hashlib.sha256(probe.read_bytes()).hexdigest() != PROBE_SHA256:
        raise ValueError(f"Missing or changed video probe: {probe}. Verify external-projects/media.lock.json.")
    return probe.resolve()


def ffprobe(*args, cwd=None):
    result = subprocess.check_output(
        ["ffprobe", "-v", "error", "-of", "json", *args], cwd=cwd
    )
    return json.loads(result)


def index_evidence(folder, source):
    manifest = json.loads((folder / "shots_manifest.json").read_text(encoding="utf-8"))
    meta, shots = manifest["metadata"], manifest["shots"]
    if not shots or meta["duration"] <= 0 or not (folder / "VIDEO.md").stat().st_size:
        raise ValueError("No usable video timeline or VIDEO.md")

    # Upstream caps sampling at one frame per 10 seconds, losing the tail of long videos.
    if meta["duration"] > 200:
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", source,
            "-vf", f"fps=20/{meta['duration']},scale=420:-2,tile=4x5",
            "-frames:v", "1", "-q:v", "3", "storyboard.jpg"
        ], cwd=folder, check=True)

    # The probe can succeed after a failed extraction or emit only a single still.
    def frames(pattern):
        return ffprobe("-show_entries", "frame=width,height", pattern, cwd=folder).get("frames", [])

    images = frames("shots/shot_%03d.jpg")
    if len(images) != len(shots) or not frames("storyboard.jpg"):
        raise ValueError("Incomplete video evidence: storyboard or shot images failed to decode")
    timeline = []
    for shot, frame in zip(shots, images):
        image = f"shots/shot_{shot['index']:03d}.jpg"
        if not (folder / image).is_file() or frame["width"] not in (480, 1440):
            raise ValueError(f"Unexpected shot evidence: {image}")
        timeline.append({**shot, "image": image, "samples": frame["width"] // 480})

    structure = {
        "review_status": "pending_visual_review",
        "duration_seconds": meta["duration"],
        "storyboard": "storyboard.jpg",
        "shot_count": len(shots),
        "median_shot_seconds": median(s["duration"] for s in shots),
        "candidate_cuts_seconds": [s["start"] for s in shots[1:]],
        "timeline_seconds": timeline,
        "has_audio": meta["has_audio"],
        "audio": manifest["audio"] if meta["has_audio"] else None,
    }
    (folder / "structure.json").write_text(
        json.dumps(structure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (folder / "VIDEO.md").open("a", encoding="utf-8") as out:
        out.write("\n## 内容与结构复核\n\n"
                  "请按 structure.json 中的时间和镜头编号引用证据。切镜属于候选边界，帧号按平均帧率估算。"
                  "samples 为 1 表示该镜头仅抽到一张图。\n\n"
                  "核对每段的主题、叙事作用、画面层次和转场。涉及系统架构时，记录能辨认的组件、"
                  "连线方向和调用顺序。区分画面所见、旁白所述与推断，未听取或转写音轨时保留未知。\n")
    return len(shots)


def analyze(source, target):
    from timeline import safe_path
    source, target = safe_path(source), safe_path(target)
    if not source.is_file():
        raise ValueError(f"Expected a local video file: {source}")
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Choose a new output directory: {target}")
    probe = checked_probe()
    # Do not hand local playlists or network references to the upstream FFmpeg calls.
    info = ffprobe("-protocol_whitelist", "file", "-format_whitelist",
                   "mov,matroska,avi,mpeg,mpegts,flv,asf,ogg,gif,m4v,h264,hevc",
                   "-select_streams", "V:0", "-show_entries", "stream=codec_type", source)
    if not info.get("streams"):
        raise ValueError("Input contains no video stream")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp).resolve() / "evidence"
        subprocess.run([sys.executable, "-I", probe, source, "-o", folder],
                       check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        count = index_evidence(folder, source)
        folder.rename(target)
    return {"status": "pending_visual_review", "shots": count, "directory": str(target.resolve())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(analyze(args.input, args.output_dir), ensure_ascii=False))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Video analysis failed: {exc}\n")


if __name__ == "__main__":
    main()
