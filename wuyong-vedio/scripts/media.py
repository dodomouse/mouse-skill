"""Local video projects. Run only trusted HTML/React code."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("MOUSE_MEDIA_HOME", "~/.local/share/mouse-skill/media")).expanduser().resolve()
NODE = HOME / "node"
MODULES = NODE / "node_modules"
ENTRIES = {"hyperframes": "index.html", "remotion": "index.jsx"}


def run(*command, cwd=None, capture=False):
    return subprocess.run(command, cwd=cwd, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def configure():
    os.environ.update(MOUSE_MEDIA_HOME=str(HOME), HYPERFRAMES_NO_TELEMETRY="1", DO_NOT_TRACK="1")
    if not (NODE / "package.json").is_file():
        raise SystemExit("Run python3 external-projects/media.py setup --only video in mouse-skill.")
    paths = []
    for tool in ("ffmpeg", "ffprobe"):
        path = Path(run("node", "-p", f'require("@{tool}-installer/{tool}").path',
                        cwd=NODE, capture=True).strip())
        if not os.access(path, os.X_OK):
            raise SystemExit(f"Missing executable: {path}")
        paths.append(str(path.parent))
    os.environ["PATH"] = os.pathsep.join([*paths, os.environ["PATH"]])
    chrome = os.environ.get("HYPERFRAMES_BROWSER_PATH") or shutil.which("google-chrome") or shutil.which("chromium")
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if not chrome and mac.is_file():
        chrome = str(mac)
    if chrome:
        os.environ["HYPERFRAMES_BROWSER_PATH"] = chrome
    return chrome


def init(project, engine):
    project.mkdir(parents=True, exist_ok=False)
    if engine == "hyperframes":
        shutil.copyfile(MODULES / "gsap/dist/gsap.min.js", project / "gsap.min.js")
    else:
        (project / "node_modules").symlink_to(MODULES, target_is_directory=True)
        shutil.copyfile(NODE / "package.json", project / "package.json")
        (project / ".gitignore").write_text("/node_modules\n")
    shutil.copyfile(ROOT / "templates" / ENTRIES[engine], project / ENTRIES[engine])


def probe(file):
    data = json.loads(run("ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,width,height,codec_name:format=duration",
                          "-of", "json", file, capture=True))
    if not any(s["codec_type"] == "video" for s in data["streams"]) or float(data["format"]["duration"]) <= 0:
        raise ValueError("No playable video")
    return data


def render(args, chrome):
    project, out = args.project.resolve(), args.output.absolute()
    engines = [k for k, f in ENTRIES.items() if (project / f).is_file()]
    if len(engines) != 1:
        raise ValueError("Expected exactly one index.html or index.jsx")
    if out.suffix.lower() != ".mp4" or out.exists() or out.is_symlink():
        raise ValueError("Choose a new .mp4 output")
    if args.audio and not args.audio.is_file():
        raise ValueError("Missing narration")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        file = Path(tmp) / "video.mp4"
        if engines[0] == "hyperframes":
            run("node", MODULES / "hyperframes/bin/hyperframes.mjs", "render", ".",
                "--output", file, "--workers", "2", "--no-best-effort", cwd=project)
        else:
            browser = [f"--browser-executable={chrome}"] if chrome else []
            run("node", MODULES / "@remotion/cli/remotion-cli.js", "render", "index.jsx",
                args.composition, file, "--concurrency=2", *browser, cwd=project)
        if args.audio:
            muxed = Path(tmp) / "narrated.mp4"
            duration = probe(file)["format"]["duration"]
            run("ffmpeg", "-v", "error", "-i", file, "-i", args.audio.resolve(), "-map", "0:v:0",
                "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-t", duration, muxed)
            file = muxed
        info = probe(file)
        if args.audio and not any(x["codec_type"] == "audio" for x in info["streams"]):
            raise ValueError("Missing audio stream")
        run("ffmpeg", "-v", "error", "-xerror", "-i", file, "-f", "null", "-")
        os.link(file, out)
        print(json.dumps(dict(engine=engines[0], output=str(out), **info), ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("doctor")
    create = sub.add_parser("init")
    create.add_argument("engine", choices=ENTRIES)
    create.add_argument("project", type=Path)
    export = sub.add_parser("render")
    export.add_argument("project", type=Path)
    export.add_argument("output", type=Path)
    export.add_argument("--composition", default="Film")
    export.add_argument("--audio", type=Path, help="Replace soundtrack, trimmed to video duration")
    analyze = sub.add_parser("analyze")
    analyze.add_argument("input", type=Path)
    analyze.add_argument("output", type=Path)
    args = parser.parse_args()
    chrome = configure()
    if args.action == "init":
        init(args.project, args.engine)
    elif args.action == "render":
        render(args, chrome)
    elif args.action == "analyze":
        run(sys.executable, Path(__file__).with_name("analyze.py"), args.input, args.output)
    else:
        print("Runtime:", HOME, "Browser:", chrome or "engine default")
        for name in ("hyperframes", "remotion", "GPT-code-video-skills"):
            print(name, run("git", "-C", HOME / name, "rev-parse", "HEAD", capture=True).strip())
        for tool in ("ffmpeg", "ffprobe"):
            print(run(tool, "-version", capture=True).splitlines()[0])
        for pkg in ("hyperframes", "remotion", "@remotion/cli"):
            print(pkg, json.loads((MODULES / pkg / "package.json").read_text())["version"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
