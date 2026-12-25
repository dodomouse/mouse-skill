"""Synthesize and transcribe WAV files through a loopback VoiceStudio API."""
import argparse
from contextlib import contextmanager, nullcontext
import hashlib
import http.client
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tarfile
import time
import unicodedata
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
FRONTEND = HOME / ("zh-frontend-" + VERSION)
TTS = ("kittentts", "omnivoice", "mlx-audio", "sherpa-onnx", "qwen3-tts", "qwen3-tts-base", "voxcpm2")

# License identifiers for the pinned examples, never a grant for a user's voice or recording.
LICENSE_MATRIX = {
    name: {"license": "Apache-2.0", "scope": "example_weights", "commercial_review": "unreviewed"}
    for name in ("kokoro", "qwen3-tts", "qwen3-tts-base", "voxcpm2", "kittentts")
}
LICENSE_MATRIX.update({
    "sherpa-onnx": {"license": "Apache-2.0", "scope": "runtime", "commercial_review": "model_specific"},
    "mlx-audio": {"scope": "runtime", "commercial_review": "model_specific"},
    "omnivoice": {"scope": "default_weights", "commercial_review": "noncommercial"},
    "xiao_ya": {"scope": "voice", "commercial_review": "noncommercial"},
})


class Blocked(ValueError):
    def __init__(self, reason, status=None):
        self.detail = {"status": "blocked", "reason": reason, "http_status": status}
        super().__init__(reason)


def workspace_path(value, *, new=False):
    path = Path(value)
    if path.is_absolute():
        path = path.relative_to(Path.cwd())
    if (path.anchor or not path.parts or ".." in path.parts or ":" in str(path)
            or "\\" in path.as_posix() or any(ord(c) < 32 for c in str(path))):
        raise ValueError("Expected a workspace-relative path without traversal")
    for part in (*reversed(path.parents), path):
        if part.is_symlink() or getattr(part, "is_junction", lambda: False)():
            raise ValueError("Links are not allowed")
    if not path.resolve().is_relative_to(Path.cwd()):
        raise ValueError("Path outside workspace")
    if new and path.exists():
        raise ValueError("Choose a new output path")
    if not new and not path.is_file():
        raise ValueError("Input must be a regular file")
    return path


def read_input(path, limit):
    with workspace_path(path).open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Input too large")
    return data


def publish(path, data):
    path = workspace_path(path, new=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "result"
        staged.write_bytes(data)
        os.link(staged, workspace_path(path, new=True))


def publish_json(path, record):
    publish(path, (json.dumps(record, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode())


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


# Missing misaki[zh] extras. misaki itself is installed via KittenTTS.
ZH_WHEELS = """cn2an==0.5.23 --hash=sha256:b19ab3c53676765c038ccdab51f69b7efa4f0b888139c34088935769241f1cbf
proces==0.1.7 --hash=sha256:308325bbc96877263f06e57e5e9c760c4b42cc722887ad60be6b18fc37d68762
pypinyin==0.55.0 --hash=sha256:d53b1e8ad2cdb815fb2cb604ed3123372f5a28c6f447571244aca36fc62a286f
pypinyin-dict==0.9.0 --hash=sha256:10cfbe40af87d704b867533177be8cd72837da9e224755dd275798e88097067a
ordered-set==4.1.0 --hash=sha256:046e1132c71fcf3330438a539928932caf51ddbc582496833e23de611de14562
"""
LOCAL_STT = ("mlx-whisper", "whisperx", "faster-whisper", "pytorch-whisper", "sherpa-onnx-asr",
             "parakeet-mlx", "nemo-parakeet", "moonshine", "funasr", "faster-whisper-isolated")


def stage_jieba(stage, target):
    # VoiceStudio uv.lock includes this sdist only via optional FunASR.
    # Copy the pure Python package and data, never execute a third-party setup.py.
    archive = Path(stage) / "jieba-0.42.1.tar.gz"
    download("https://files.pythonhosted.org/packages/c6/cb/"
             "18eeb235f833b726522d7ebed54f2278ce28ba9438e3135ab0278d9792a2/jieba-0.42.1.tar.gz",
             archive, "055ca12f62674fafed09427f176506079bc135638a14e23e25be909131928db2")
    with tarfile.open(archive) as bundle:
        files = [m for m in bundle if m.name.startswith("jieba-0.42.1/jieba/") and m.isfile()]
        if not files or sum(m.size for m in files) > MAX_BYTES:
            raise ValueError("Unexpected jieba package")
        bundle.extractall(stage, members=files, filter="data")
    (Path(stage) / "jieba-0.42.1" / "jieba").rename(target / "jieba")


def install_frontend():
    verify_source()
    if not PYTHON.is_file() or RUNTIME.is_symlink():
        raise ValueError("Run setup first")
    if FRONTEND.exists() or FRONTEND.is_symlink():
        raise ValueError("Chinese frontend directory already exists")
    with tempfile.TemporaryDirectory(dir=HOME) as stage:
        target = Path(stage) / "frontend"
        subprocess.run(["uv", "--no-config", "pip", "install", "--python", PYTHON,
                        "--target", target, "--require-hashes", "--no-build", "--no-deps",
                        "-r", "-"], input=ZH_WHEELS.encode(), cwd=stage, check=True, timeout=300)
        stage_jieba(stage, target)
        subprocess.run([PYTHON, "-IB", "-c", "import sys; sys.path.insert(0,sys.argv[1]); "
                        "import pypinyin, cn2an, misaki.zh", target], cwd=stage, check=True, timeout=30)
        target.rename(FRONTEND)
    print(FRONTEND)


def local_options():
    options = {}
    for key, allowed in (("OMNIVOICE_ASR_BACKEND", LOCAL_STT),
                         ("OMNIVOICE_ALIGN_DEVICE", ("mps", "cpu", "cuda"))):
        if value := os.environ.get(key):
            if value not in allowed:
                raise ValueError(f"Unsupported local {key}")
            options[key] = value
    for key in ("OMNIVOICE_SHERPA_MODEL", "OMNIVOICE_MLX_AUDIO_MODEL", "ASR_MODEL", "ASR_MODEL_FASTER"):
        if not (value := os.environ.get(key)):
            continue
        path = Path(value)
        if path.is_absolute():
            if not path.is_dir() or any(p.is_symlink() for p in [path, *path.parents]):
                raise ValueError(f"Invalid local model directory for {key}")
        elif (key == "OMNIVOICE_SHERPA_MODEL" or ".." in value
              or not re.fullmatch(r"[A-Za-z0-9_][\w.-]*(?:/[A-Za-z0-9_][\w.-]*)?", value)):
            raise ValueError(f"Expected a model name or absolute local directory for {key}")
        options[key] = value
    return options


def server_env(port, allow_downloads):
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
    env.update(local_options())
    if FRONTEND.is_symlink():
        raise ValueError("Unexpected frontend link")
    if FRONTEND.is_dir():
        env["PYTHONPATH"] += os.pathsep + str(FRONTEND)
    if not allow_downloads:
        env["HF_HUB_OFFLINE"] = "1"
    return env


def server_command():
    return [str(PYTHON), "-B", str(SOURCE / "backend/main.py")]


def serve(port, allow_downloads):
    os.execve(PYTHON, server_command(), server_env(port, allow_downloads))


@contextmanager
def auto_serve(port, model=None):
    """Reuse a verified service or own one offline child for the whole operation."""
    try:
        health(port)
    except ConnectionRefusedError:
        pass
    else:
        yield False
        return

    env = server_env(port, False)
    if model == "mlx-audio" or (CACHE / "models--mlx-community--Kokoro-82M-bf16").is_dir():
        env.setdefault("OMNIVOICE_MLX_AUDIO_MODEL", "kokoro")
    if model in ("mlx-audio", "qwen3-tts-base"):
        env["OMNIVOICE_TTS_BACKEND"] = "mlx-audio"
    child = subprocess.Popen(server_command(), env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 60
        while True:
            if child.poll() is not None:
                raise Blocked("temporary_voicestudio_exited")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise Blocked("temporary_voicestudio_timeout")
            try:
                health(port, timeout=min(4, remaining))
            except Blocked as exc:
                # 0.6.1 serves HTTP 503 while importing its model runtime.
                if exc.detail["http_status"] != 503:
                    raise
            except (ConnectionRefusedError, ConnectionResetError, TimeoutError):
                pass
            else:
                if child.poll() is not None:
                    raise Blocked("temporary_voicestudio_exited")
                break
            time.sleep(min(0.25, max(0, deadline - time.monotonic())))
        yield True
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def request(port, payload=None, *, route="/health", content_type="application/json", timeout=4):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=600 if payload else timeout)
    try:
        if payload:
            if isinstance(payload, dict):
                route = "/v1/audio/speech"
                payload = json.dumps(payload, allow_nan=False).encode()
            conn.request("POST", route, payload, {"Content-Type": content_type})
        else:
            conn.request("GET", route)
        response = conn.getresponse()
        if response.status != 200:
            reasons = {400: "invalid_request_or_inactive_model", 403: "permission_or_license_required",
                       409: "asr_weights_missing" if route.endswith("transcriptions") else "conflict"}
            raise Blocked(reasons.get(response.status, "voicestudio_http_error"), response.status)
        if response.getheader("x-omnivoice-backend") != VERSION:
            raise ValueError(f"Expected VoiceStudio {VERSION} on loopback port {port}")
        limit = MAX_BYTES if route.endswith("/speech") else 8 * 1024 * 1024
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Response too large")
        return data
    finally:
        conn.close()


def health(port, *, timeout=None):
    info = json.loads(request(port) if timeout is None else request(port, timeout=timeout))
    if not isinstance(info, dict) or info.get("status") != "ok" or info.get("version") != VERSION:
        raise ValueError("VoiceStudio is not ready")
    return info["version"]


def local_engines(port, kind):
    info = json.loads(request(port, route="/v1/models"))
    if not isinstance(info, dict) or not isinstance(info.get("data"), list):
        raise ValueError("Malformed model inventory")
    ids = []
    for row in info["data"]:
        meta = row.get("voicestudio") if isinstance(row, dict) else None
        if (isinstance(meta, dict) and meta.get("kind") == kind
                and meta.get("alias_for_active_engine") is False and isinstance(row.get("id"), str)):
            ids.append(row["id"])
    return ids


def weight_inventory():
    inventory = set()
    for folder in CACHE.glob("models--*/snapshots/*"):
        if folder.is_symlink():
            continue
        for path in folder.iterdir() if folder.is_dir() else ():
            if (path.suffix in (".bin", ".safetensors", ".onnx", ".pt")
                    and path.is_file() and path.stat().st_size > 0
                    and path.resolve().is_relative_to(CACHE.resolve())):
                inventory.add(folder.parent.parent.name)
                break
    return sorted(inventory)


def optional_inventory(port, route):
    """Older local deployments can omit extension routes. Keep identity errors fatal."""
    try:
        data = json.loads(request(port, route=route))
    except (Blocked, OSError, http.client.HTTPException, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def engine_row(inventory, key, model):
    rows = inventory.get(key)
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict) and row.get("id") == model:
                return row
    return {}


def check_voice(row, voices, route, voice):
    """Distinguish engine presets, saved profiles and aliases for the default voice."""
    presets = row.get("preset_voices")
    known = {v for v in presets if isinstance(v, str)} if isinstance(presets, list) else set()
    profiles = set()
    aliases = set()
    for item in voices or []:
        if isinstance(item, str):
            known.add(item)
            continue
        if not isinstance(item, dict):
            continue
        owner = item.get("engine") or item.get("engine_id") or item.get("model")
        if owner and owner != route:
            continue
        target = {"profile": profiles, "openai_alias": aliases}.get(str(item.get("type")), known)
        for key in ("voice_id", "id", "name"):
            if key == "name" and item.get("addressable_by_name") is False:
                continue
            if isinstance(item.get(key), str) and item[key]:
                target.add(item[key])
    if voice == "default":
        return bool(row.get("default_voice")), False
    name = unicodedata.normalize("NFKC", voice).strip().casefold()
    if name in {item.casefold() for item in aliases}:
        raise Blocked("voice_not_found_or_fallback_risk")
    # A profile resolves before a preset. Preset-only engines can ignore that profile.
    if voice in profiles:
        if route == "kittentts" or (row.get("supports_cloning") is False and not row.get("supports_voice_design")):
            raise Blocked("voice_not_found_or_fallback_risk")
        return True, True
    if voice in known:
        return True, False
    if voices or isinstance(presets, list):
        raise Blocked("voice_not_found_or_fallback_risk")
    return False, False


def preflight(port, model, voice, strict=False):
    engines = optional_inventory(port, "/engines/tts")
    active = engines.get("active")
    if not isinstance(active, str) or not active.strip():
        active = None
    if model == "omnivoice" and active not in (None, "omnivoice", "omnivoice-subprocess"):
        # VoiceStudio resolves the explicit OmniVoice ID to its active engine.
        raise Blocked("active_engine_mismatch")
    route = model
    row = engine_row(engines, "backends", model)
    if model == "qwen3-tts-base" and not row:
        # 0.6.1 exposes Base as an MLX model key, not an independent engine ID.
        if active != "mlx-audio" or engines.get("active_model") not in (
                "qwen3-tts-base", "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit"):
            raise Blocked("qwen3_tts_base_not_active")
        route = active
        row = engine_row(engines, "backends", route)
    inventory = optional_inventory(port, "/v1/audio/voices")
    row = {**engine_row(inventory, "engines", route), **row}
    if row.get("available") is False:
        raise Blocked("tts_engine_unavailable")
    if row.get("license_required") and row.get("license_accepted") is False:
        raise Blocked("permission_or_license_required")
    voices = inventory.get("voices")
    matched, profile = check_voice(row, voices if isinstance(voices, list) else [], route, voice)
    if model == "qwen3-tts-base" and not profile:
        raise Blocked("qwen3_tts_base_requires_reference_profile")
    verified = bool(matched and active and isinstance(voices, list) and (row or active == route))
    if strict and not verified:
        raise Blocked("voice_unverified")
    return {"requested_model": model, "routed_engine": route, "observed_active_engine": active,
            "observed_active_model": engines.get("active_model"),
            "voice_verification": "verified" if verified else "unverified"}


def doctor(port):
    modules = ("pypinyin", "cn2an", "jieba", "misaki")
    report = {"source": str(SOURCE), "runtime_python": PYTHON.is_file(), "zh_frontend": dict.fromkeys(modules),
              "tts_engines": [], "active_local_asr": [], "profile_count": None,
              "license_matrix": LICENSE_MATRIX, "observed_active_engine": None,
              "voice_verification": "unverified", "voice_inventory_available": False,
              "license_notes": ["OmniVoice default weights and Xiao Ya are for noncommercial use.",
                                "Check the selected model, voice and input rights before use."],
              "port": port, "xiao_ya_cache": (CACHE / ZH_MODEL / "tokens.txt").is_file(),
              "kitten_cache": (CACHE / EN_MODEL / "snapshots" / REV / "config.json").is_file()}
    if PYTHON.is_file() and not RUNTIME.is_symlink() and not FRONTEND.is_symlink():
        try:
            check = ("import sys, json, importlib.util as u; sys.path.insert(0,sys.argv[1]); "
                     "print(json.dumps({k:u.find_spec(k) is not None for k in sys.argv[2:]}))")
            report["zh_frontend"] = json.loads(subprocess.check_output(
                [PYTHON, "-IB", "-c", check, FRONTEND, *modules], timeout=10))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            report["frontend_error"] = str(exc)
    # Inventory only. Cached files do not prove that the active engine can load a model.
    report["cached_models"] = weight_inventory()
    report["asr_weight_candidates"] = [name for name in report["cached_models"]
                                       if any(k in name.lower() for k in ("whisper", "asr", "parakeet"))]
    try:
        verify_source()
        report["source_commit"] = COMMIT
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        report["source_error"] = str(error)
    try:
        report["server_version"] = health(port)
        report["tts_engines"] = [i for i in local_engines(port, "tts") if i in TTS]
        report["active_local_asr"] = [i for i in local_engines(port, "stt") if i in LOCAL_STT]
        engines = optional_inventory(port, "/engines/tts")
        report["observed_active_engine"] = engines.get("active")
        report["observed_active_model"] = engines.get("active_model")
        voices = optional_inventory(port, "/v1/audio/voices").get("voices")
        if isinstance(voices, list):
            report["profile_count"] = sum(isinstance(v, dict) and v.get("type") == "profile" for v in voices)
            report["voice_inventory_available"] = True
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
        return {"sample_count": frames, "seconds": frames / rate, "sample_rate": rate, "channels": wav.getnchannels(),
                "sha256": hashlib.sha256(data).hexdigest()}


def validate_instruct(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 512
            or not value.isprintable()):
        raise ValueError("Expected 1–512 nonblank instruct characters without controls")


def validate_speech(text, model, language, voice, speed, instruct=None):
    if instruct is not None:
        validate_instruct(instruct)
    if not isinstance(text, str) or not text.strip() or len(text) > 4096 or "\x00" in text:
        raise ValueError("Provide 1–4096 characters of narration")
    if (type(speed) not in (float, int) or not 0.25 <= speed <= 4 or not math.isfinite(speed)):
        raise ValueError("Expected finite speed in [0.25, 4]")
    if model not in TTS:
        raise ValueError("Specify a local VoiceStudio engine")
    if language is not None and (not isinstance(language, str) or not re.fullmatch("[a-z]{2}", language)):
        raise ValueError("Expected a lowercase ISO 639-1 language code")
    if model == "kittentts" and language not in (None, "en"):
        raise ValueError("KittenTTS supports English only")
    if (not isinstance(voice, str) or not voice.strip() or not re.fullmatch(r"[^/\\\x00-\x1f]{1,128}", voice)):
        raise ValueError("Expected a VoiceStudio voice id")
    text.encode()
    voice.encode()


def synthesize(args):
    text = args.text if args.text is not None else sys.stdin.read(4097)
    speed = getattr(args, "speed", 1.0)
    voice = args.voice if args.voice is not None else "default"
    instruct = getattr(args, "instruct", None)
    validate_speech(text, args.model, args.language, voice, speed, instruct)
    path = workspace_path(args.output, new=True)
    if path.suffix.lower() != ".wav" or args.backend != "voicestudio":
        raise ValueError("Expected local VoiceStudio and a new .wav file")
    health(args.port)
    selection = preflight(args.port, args.model, voice, getattr(args, "strict_voice", False))
    payload = {"input": text, "model": selection["routed_engine"], "language": args.language,
               "voice": voice, "response_format": "wav", "speed": speed}
    if instruct is not None:
        payload["instruct"] = instruct
    data = request(args.port, payload)
    result = inspect_wav(data)
    publish(path, data)
    return dict(result, backend=args.backend, model=args.model, speed=speed, output=str(path.resolve()), **selection)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="Install the pinned VoiceStudio runtime via uv")
    commands.add_parser("install-zh-frontend", help="Install hash-pinned Mandarin dependencies separately")
    batch = commands.add_parser("batch", help="Synthesize each jobs.json entry into a new directory")
    batch.add_argument("jobs")
    batch.add_argument("out_dir")
    batch.add_argument("--strict-voice", action="store_true")
    align = commands.add_parser("align-takes", help="Transcribe narration WAVs and publish a word manifest")
    align.add_argument("takes")
    align.add_argument("out_dir")
    align.add_argument("--engine", required=True, choices=LOCAL_STT)
    align.add_argument("--language", default="zh")
    asr = commands.add_parser("transcribe", help="Transcribe a WAV with a local VoiceStudio engine")
    asr.add_argument("input")
    asr.add_argument("--engine", required=True)
    asr.add_argument("--language", default="zh")
    asr.add_argument("--output", required=True)
    models = commands.add_parser("install-model", help="Download one pinned local voice model")
    models.add_argument("name", choices=["kittentts", "xiao-ya-noncommercial"])
    commands.add_parser("doctor", help="Report checkout, runtime and live service separately")
    server = commands.add_parser("serve", help="Start the isolated VoiceStudio service in foreground")
    server.add_argument("--allow-downloads", action="store_true", help="Allow Hugging Face model downloads")
    speech = commands.add_parser("synthesize", help="Write a new WAV in the working directory")
    speech.add_argument("--backend", choices=("voicestudio",), default="voicestudio")
    speech.add_argument("--text", help="Narration (defaults to standard input)")
    speech.add_argument("--model", help="Local VoiceStudio engine ID, e.g. kittentts")
    speech.add_argument("--language", help="ISO 639-1 language code")
    speech.add_argument("--voice", help="VoiceStudio preset/profile")
    speech.add_argument("--strict-voice", action="store_true", help="Require a verified voice selection before synthesis")
    speech.add_argument("--instruct", help="Optional style instruction for compatible engines")
    speech.add_argument("--speed", type=float, default=1.0)
    speech.add_argument("--output", required=True)
    for cmd in (speech, batch, align):
        cmd.add_argument("--auto-serve", action="store_true",
                         help="Reuse a ready service or start and reap one offline VoiceStudio process")
    for name in ("doctor", "serve", "synthesize", "batch", "transcribe", "align-takes"):
        commands.choices[name].add_argument("--port", type=int, default=3900)
    args = parser.parse_args()
    if args.command == "install-model":
        install_model(args.name)
        return
    if args.command == "install-zh-frontend":
        install_frontend()
        return
    if args.command == "setup":
        setup()
        return
    if not 1 <= args.port <= 65535:
        parser.error("invalid TCP port")
    if args.command == "serve":
        serve(args.port, args.allow_downloads)
        return
    managed = getattr(args, "auto_serve", False)
    with auto_serve(args.port, getattr(args, "model", None)) if managed else nullcontext(False) as started:
        result = execute(args)
    if managed:
        result["auto_served"] = started
    print(json.dumps(result, ensure_ascii=False))


def execute(args):
    if args.command == "batch":
        from batch import run_batch
        result = run_batch(args.jobs, args.out_dir, args.port, strict_voice=args.strict_voice)
    elif args.command == "align-takes":
        from align import align_takes
        result = align_takes(args.takes, args.out_dir, args.engine, args.language, args.port)
    elif args.command == "transcribe":
        from transcribe import transcribe
        result = transcribe(args.input, args.output, args.engine, args.language, args.port)
    else:
        result = doctor(args.port) if args.command == "doctor" else synthesize(args)
    return result


if __name__ == "__main__":
    sys.modules["voice"] = sys.modules[__name__]
    try:
        main()
    except Blocked as exc:
        print(json.dumps(exc.detail))
        sys.exit(2)
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError, wave.Error,
            tarfile.TarError, EOFError, http.client.HTTPException) as exc:
        sys.exit(f"Voice operation failed ({type(exc).__name__}): {exc}")
