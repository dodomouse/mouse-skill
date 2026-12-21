"""Synthesize verified WAV narration via a local VoiceStudio API or macOS say."""
import argparse
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tarfile
import wave

VERSION = "0.6.1"
COMMIT = "941939f6a75fe71b21fe3d62d9de0f4795b8bc4a"
HOME = Path(os.environ.get("MOUSE_MEDIA_HOME", "~/.local/share/mouse-skill/media")).expanduser().resolve()
SOURCE = HOME / "VoiceStudio"
RUNTIME = HOME / ("voice-runtime-" + VERSION)
PYTHON = RUNTIME / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MAX_BYTES = 128 * 1024 * 1024
CACHE = HOME / "voice-data" / "models"
ZH_MODEL = "vits-piper-zh_CN-xiao_ya-medium-int8"
EN_MODEL = "models--KittenML--kitten-tts-mini-0.8"
REV = "c02725660cea441db4c383af69f1f26f5cd00947"


def download(url, destination, sha256):
    digest = hashlib.sha256()
    subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                    "--proto", "=https", "--retry", "2", "--max-time", "180",
                    "--max-filesize", str(MAX_BYTES), "--output", destination, url], check=True)
    with destination.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != sha256:
        raise ValueError("Model checksum mismatch")


def install_model(model):
    """Install only the named model in a fresh cache directory."""
    name = ZH_MODEL if model == "xiao-ya-noncommercial" else EN_MODEL
    CACHE.mkdir(parents=True, exist_ok=True)
    target = CACHE / name
    if target.exists() or target.is_symlink():
        raise ValueError(f"Model cache already exists: {target}. Preserve it or choose a fresh MOUSE_MEDIA_HOME.")
    with tempfile.TemporaryDirectory(dir=CACHE) as stage:
        folder = Path(stage) / name
        if name == ZH_MODEL:
            archive = Path(stage) / (name + ".tar.bz2")
            download("https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/" + archive.name,
                     archive, "eab027e194e70289233cf12308373611fa4e2e96ef2d97354ef433ab663d831f")
            with tarfile.open(archive) as bundle:
                bundle.extractall(stage, filter="data")
        else:
            folder.joinpath("refs").mkdir(parents=True)
            folder.joinpath("refs/main").write_text(REV, encoding="ascii")
            snapshot = folder / "snapshots" / REV
            snapshot.mkdir(parents=True)
            for filename, digest in {
                "config.json": "6b160bc9b19e24ecb21e84bc14f8a7da21fdf47ec72d42450bc5cf514b61804a",
                "voices.npz": "40ad2638952b77b7b2f30127e2608e169fc69dd256b53bd8aaa3409a33193c42",
                "kitten_tts_mini_v0_8.onnx": "0f5bbae4fc4800c98dbc544a87ecfa79510de2fb8222db30d12e5bfe9177df91",
            }.items():
                download(f"https://huggingface.co/KittenML/kitten-tts-mini-0.8/resolve/{REV}/{filename}",
                         snapshot / filename, digest)
        folder.rename(target)
    print(target)


def verify_source():
    def git(*args):
        return subprocess.check_output(["git", "-C", SOURCE, *args], text=True, stderr=subprocess.DEVNULL).strip()

    if (SOURCE.is_symlink() or not (SOURCE / ".git").is_dir()
            or git("rev-parse", "HEAD") != COMMIT
            or git("status", "--porcelain", "--untracked-files=normal")):
        raise ValueError("Missing or modified VoiceStudio checkout. Run external-projects/media.py setup --only voice.")


def setup():
    verify_source()
    if RUNTIME.is_symlink():
        raise ValueError("Unexpected runtime symlink")
    subprocess.run(["uv", "sync", "--frozen", "--no-default-groups", "--no-install-project", "--no-build",
                    "--python", "3.11", "--group", "cpu"], cwd=SOURCE,
                   env=dict(os.environ, UV_PROJECT_ENVIRONMENT=str(RUNTIME)), check=True)


def serve(port, allow_downloads):
    verify_source()
    if not PYTHON.is_file() or RUNTIME.is_symlink():
        raise ValueError("Run setup first")
    # Keep the backend's preferences, database and model cache separate from the desktop app.
    home = HOME / "voice-data"
    home.mkdir(mode=0o700, exist_ok=True)
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "LANG", "TMP", "TMPDIR", "TEMP")
           if key in os.environ}
    env.update(HOME=str(home), USERPROFILE=str(home), OMNIVOICE_DATA_DIR=str(home / "data"),
               OMNIVOICE_CACHE_DIR=str(home / "models"), OMNIVOICE_ANALYTICS_DISABLED="1",
               OMNIVOICE_BIND_HOST="127.0.0.1", OMNIVOICE_PORT=str(port), PYTHONPATH=str(SOURCE),
               OMNIVOICE_PRELOAD_CAPTURE_ASR="0", OMNIVOICE_PRELOAD_WATERMARK="0",
               OMNIVOICE_PRELOAD_TTS_ASR="0", HF_HUB_DISABLE_TELEMETRY="1")
    if os.environ.get("OMNIVOICE_SHERPA_MODEL"):
        env["OMNIVOICE_SHERPA_MODEL"] = str(Path(os.environ["OMNIVOICE_SHERPA_MODEL"]).resolve())
    if not allow_downloads:
        env["HF_HUB_OFFLINE"] = "1"
    os.execve(PYTHON, [str(PYTHON), "-B", str(SOURCE / "backend/main.py")], env)


def request(port, payload=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=600 if payload else 4)
    try:
        if payload:
            conn.request("POST", "/v1/audio/speech", json.dumps(payload).encode(),
                         {"Content-Type": "application/json"})
        else:
            conn.request("GET", "/health")
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"VoiceStudio HTTP {response.status}. Check startup, model and language.")
        if response.getheader("x-omnivoice-backend") != VERSION:
            raise ValueError(f"Expected VoiceStudio {VERSION} on loopback port {port}")
        limit = MAX_BYTES if payload else 65536
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Response too large")
        return data
    finally:
        conn.close()


def health(port):
    info = json.loads(request(port))
    if not isinstance(info, dict) or info.get("status") != "ok" or info.get("version") != VERSION:
        raise ValueError("VoiceStudio is not ready")
    return info["version"]


def doctor(port):
    report = {"source": str(SOURCE), "runtime_python": PYTHON.is_file(), "say": shutil.which("say"),
              "port": port, "xiao_ya_cache": (CACHE / ZH_MODEL / "tokens.txt").is_file(),
              "kitten_cache": (CACHE / EN_MODEL / "snapshots" / REV / "config.json").is_file()}
    try:
        verify_source()
        report["source_commit"] = COMMIT
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        report["source_error"] = str(error)
    try:
        report["server_version"] = health(port)
    except (OSError, ValueError, http.client.HTTPException) as error:
        report["server_error"] = str(error)
    return report


def inspect_wav(data):
    with wave.open(io.BytesIO(data), "rb") as wav:
        frames, rate = wav.getnframes(), wav.getframerate()
        frame_size = wav.getnchannels() * wav.getsampwidth()
        if not frames or not rate or len(data) > MAX_BYTES or frames * frame_size > len(data):
            raise ValueError("Invalid WAV size, sample rate or duration")
        pcm = wav.readframes(frames)
        if len(pcm) != frames * frame_size or not any(pcm):
            raise ValueError("Truncated or silent audio")
        return {"seconds": frames / rate, "sample_rate": rate, "channels": wav.getnchannels(),
                "sha256": hashlib.sha256(data).hexdigest()}


def synthesize(args):
    text = args.text if args.text is not None else sys.stdin.read(4097)
    if not text.strip() or len(text) > 4096:
        raise ValueError("Provide 1–4096 characters of narration")
    path = Path(args.output)
    if (path.suffix.lower() != ".wav" or not path.resolve().is_relative_to(Path.cwd())
            or path.is_symlink() or path.exists()):
        raise ValueError("Expected a new .wav file in the current workspace")
    if args.backend == "say":
        if sys.platform != "darwin" or args.model or args.language:
            raise ValueError("macOS say accepts --voice only")
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "speech.wav"
            subprocess.run(["/usr/bin/say", "-v", args.voice or "Tingting", "-o", out,
                            "--file-format=WAVE", "--data-format=LEI16@24000"],
                           input=text.encode(), timeout=300, check=True)
            data = out.read_bytes()
    else:
        if args.model not in ("kittentts", "omnivoice", "mlx-audio", "sherpa-onnx"):
            raise ValueError("Specify a local engine: kittentts, omnivoice, mlx-audio or sherpa-onnx")
        if args.model == "kittentts" and args.language not in (None, "en"):
            raise ValueError("KittenTTS supports English only")
        health(args.port)
        data = request(args.port, {"input": text, "model": args.model, "language": args.language,
                                   "voice": args.voice or "default", "response_format": "wav"})
    result = inspect_wav(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "audio.wav"
        staged.write_bytes(data)
        os.link(staged, path)
    return dict(result, backend=args.backend, model=args.model, output=str(path.resolve()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="Install the pinned VoiceStudio runtime via uv")
    models = commands.add_parser("install-model", help="Download one pinned local voice model")
    models.add_argument("name", choices=["kittentts", "xiao-ya-noncommercial"])
    commands.add_parser("doctor", help="Report checkout, runtime and live service separately")
    server = commands.add_parser("serve", help="Start the isolated VoiceStudio service in foreground")
    server.add_argument("--allow-downloads", action="store_true", help="Allow Hugging Face model downloads")
    speech = commands.add_parser("synthesize", help="Write a new WAV in the working directory")
    speech.add_argument("--backend", choices=("voicestudio", "say"), default="voicestudio")
    speech.add_argument("--text", help="Narration (defaults to standard input)")
    speech.add_argument("--model", help="Local VoiceStudio engine ID, e.g. kittentts")
    speech.add_argument("--language", help="ISO 639-1 language code")
    speech.add_argument("--voice", help="VoiceStudio preset/profile or macOS system voice")
    speech.add_argument("--output", required=True)
    for name in ("doctor", "serve", "synthesize"):
        commands.choices[name].add_argument("--port", type=int, default=3900)
    args = parser.parse_args()
    if args.command == "install-model":
        install_model(args.name)
        return
    if args.command == "setup":
        setup()
        return
    if not 1 <= args.port <= 65535:
        parser.error("invalid TCP port")
    if args.command == "serve":
        serve(args.port, args.allow_downloads)
    result = doctor(args.port) if args.command == "doctor" else synthesize(args)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError, wave.Error, tarfile.TarError, EOFError, http.client.HTTPException) as exc:
        sys.exit(f"Voice operation failed ({type(exc).__name__}): {exc}")
