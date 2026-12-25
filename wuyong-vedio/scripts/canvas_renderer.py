"""Render a trusted offline canvas composition using a disposable browser profile."""
import base64
from contextlib import contextmanager, nullcontext
from fractions import Fraction
import hashlib
from http.client import HTTPConnection
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

import shot_cache
import timeline


def find_browser() -> Path | None:
    override = os.environ.get("WUYONG_BROWSER_BIN")
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/opt/google/chrome/chrome", "/usr/lib/chromium/chromium", "/opt/microsoft/msedge/msedge",
    ]
    if os.name == "nt":
        for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            if os.environ.get(key):
                candidates.extend(Path(os.environ[key]) / suffix for suffix in
                                  ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"))
    candidates.extend(shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"))
    for entry in ([override] if override else candidates):
        if not entry:
            continue
        path = Path(entry).expanduser()
        if (path.is_absolute() and path.is_file() and os.access(path, os.X_OK)
                and not any(p.is_symlink() or getattr(p, "is_junction", lambda: False)()
                            for p in (path, *path.parents))):
            return path
    return None


def validate_spec(spec):
    """Validate the same v1 contract as the authoring CLI, plus cross references."""
    timeline._check("autopilot", spec)
    if type(spec["schema_version"]) is not int or len(timeline._encode(spec)) > 8*1024*1024:
        raise ValueError("Invalid autopilot document")
    scenes = timeline._by_id(spec["scenes"])
    if any(len(key) > 59 and s["visual"]["kind"] != "external_clip" for key, s in scenes.items()):
        raise ValueError("Scene id exceeds 59 characters after reserving the anim_ asset prefix")
    cover = spec.get("cover", {})
    if "scene_id" in cover and cover["scene_id"] not in scenes:
        raise ValueError("Unknown cover scene_id")
    entities = timeline._by_id(spec.get("entity_bible", []))
    canvas = spec.get("canvas", {})
    fps = spec.get("fps", {"num": 30, "den": 1})
    if (any(type(v) is not int for v in (*canvas.values(), *fps.values()))
            or not 1 <= Fraction(fps["num"], fps["den"]) <= 120):
        raise ValueError("Expected integer dimensions and 1–120 fps")
    for scene in scenes.values():
        if any(key not in entities for key in scene.get("entity_ids", [])):
            raise ValueError("Unknown scene entity id")
        if type(scene.get("pause_ms", 0)) is not int:
            raise ValueError("Invalid pause_ms")
        v = scene["visual"]
        if type(v.get("clip_in_us", 0)) is not int:
            raise ValueError("Invalid clip_in_us")
        if v["kind"] == "flow_diagram":
            nodes = timeline._by_id(v["nodes"])
            for edge in v.get("edges", []):
                a, b = edge["from"], edge["to"]
                if a not in nodes or b not in nodes or a == b:
                    raise ValueError("Invalid flow edge endpoints")
        for m in v.get("metrics", v.get("specs", [])):
            if abs(m["value"]) > 1.7976931348623157e308 or not math.isfinite(m["value"]):
                raise ValueError("Metric outside browser numeric range")


def _base_ledger(base_assets):
    if base_assets is None:
        return {"schema_version": 1, "items": []}
    assets, _ = timeline._load(base_assets)
    timeline._check("assets", assets)
    timeline._by_id(assets["items"])
    for item in assets["items"]:
        if timeline.sha256(timeline._local(item["path"])) != item["sha256"]:
            raise ValueError("Base asset digest mismatch")
        timeline._check_rights(item)
    return assets


def _product_images(scenes, assets):
    items = timeline._by_id(assets["items"])
    urls = {}
    formats = {".png": ("png", "png"), ".jpg": ("mjpeg", "jpeg"),
               ".jpeg": ("mjpeg", "jpeg"), ".webp": ("webp", "webp")}
    total_bytes = total_pixels = 0
    for scene in scenes:
        key = scene["visual"].get("image_asset_id")
        if key is None or key in urls:
            continue
        item = items.get(key)
        if not item or item["kind"] != "image":
            raise ValueError(f"Missing or non-image product asset: {key}")
        path = timeline._local(item["path"])
        if path.suffix.lower() not in formats:
            raise ValueError("Product images must be local PNG, JPEG or WebP files")
        codec, mime = formats[path.suffix.lower()]
        # Budget both base64 expansion and decoded browser surfaces across unique photos.
        total_bytes += path.stat().st_size
        if total_bytes > 64*1024*1024:
            raise ValueError("Inline product images exceed 64 MiB")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError("Product asset digest mismatch")
        if mime == "webp" and raw[12:16] == b"VP8X" and len(raw) > 20 and raw[20] & 2:
            raise ValueError("Animated WebP is not deterministic")
        try:
            # Probe the exact bytes going into the document, never an author URL.
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-protocol_whitelist", "pipe",
                 "-format_whitelist", "png_pipe,jpeg_pipe,webp_pipe", "-show_entries",
                 "stream=codec_name,width,height", "-of", "json", "pipe:0"],
                input=raw, capture_output=True, check=True, timeout=30)
            stream, = json.loads(probe.stdout)["streams"]
            dimensions = timeline._canvas(stream)
        except (KeyError, TypeError, ValueError, subprocess.SubprocessError) as exc:
            raise ValueError(f"Invalid product image: {key}") from exc
        if stream["codec_name"] != codec:
            raise ValueError("Product image format does not match extension")
        total_pixels += dimensions["width"] * dimensions["height"]
        if total_pixels > 96_000_000:
            raise ValueError("Product image decode budget exceeded")
        urls[key] = f"data:image/{mime};base64," + base64.b64encode(raw).decode("ascii")
    return urls


def preview_html(spec, frame_counts, *, base_assets=None):
    return _preview(spec, frame_counts, _base_ledger(base_assets))


def _settings(spec):
    return dict(title=spec["title"], subtitle=spec.get("subtitle", ""),
                fps=spec.get("fps", {"num": 30, "den": 1}),
                canvas=spec.get("canvas", dict(width=1280, height=720)),
                preset=spec.get("motion_preset", "explainer_geometric"),
                accent=spec.get("brand_color", spec.get("accent", "#45E5C5")),
                secondary=spec.get("secondary_accent", "#8FB5FF"),
                customHaze="brand_color" in spec or "secondary_accent" in spec)


def _preview(spec, frame_counts, assets):
    validate_spec(spec)
    fps = spec.get("fps", {"num": 30, "den": 1})
    if (not isinstance(frame_counts, list) or len(frame_counts) != len(spec["scenes"])
            or any(type(n) is not int or n < 1 for n in frame_counts)
            or sum(frame_counts)*fps["den"] > timeline.MAX_SECONDS*fps["num"]):
        raise ValueError("Invalid frame counts or duration exceeds 600 seconds")
    # Publish only picture data. Narration text, voice and instructions stay private.
    payload = dict(_settings(spec), counts=frame_counts,
                   images=_product_images(spec["scenes"], assets),
                   scenes=[{k: v for k, v in scene["visual"].items() if k != "prompt_notes"}
                           for scene in spec["scenes"]])
    data = json.dumps(payload, ensure_ascii=True, allow_nan=False, indent=2)
    return _HTML.replace("__CONFIG__", data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026"))


class _CDP:
    """One synchronous RFC 6455 client, confined to this browser's page socket."""
    def __init__(self, url, port):
        endpoint = urlsplit(url)
        if (endpoint.scheme != "ws" or endpoint.hostname != "127.0.0.1" or endpoint.port != port
                or not re.fullmatch(r"/devtools/page/[a-zA-Z0-9-]+", endpoint.path)):
            raise ValueError("Unexpected browser endpoint")
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=20)
        self.reader = self.sock.makefile("rb")
        self.seq = 0
        try:
            key = base64.b64encode(os.urandom(16)).decode()
            self.sock.sendall((f"GET {endpoint.path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                               "Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                               f"Sec-WebSocket-Key: {key}\r\n\r\n").encode())
            if not self.reader.readline(1024).startswith(b"HTTP/1.1 101 "):
                raise ValueError("Chrome refused WebSocket upgrade")
            headers = {}
            for _ in range(64):
                row = self.reader.readline(4096)
                if row == b"\r\n":
                    break
                name, value = row.split(b":", 1)
                headers[name.lower()] = value.strip()
            else:
                raise ValueError("Invalid WebSocket headers")
            challenge = (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
            if headers.get(b"sec-websocket-accept") != base64.b64encode(hashlib.sha1(challenge).digest()):
                raise ValueError("WebSocket accept mismatch")
        except BaseException:
            self.close()
            raise

    def close(self):
        self.reader.close()
        self.sock.close()

    def _send(self, data, opcode=1):
        n = len(data)
        length = (bytes([128+n]) if n < 126 else
                  b"\xfe"+struct.pack("!H", n) if n < 65536 else b"\xff"+struct.pack("!Q", n))
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes([128+opcode])+length+mask+masked)

    def _read(self, n):
        data = self.reader.read(n)
        if len(data) != n:
            raise ConnectionError("Browser disconnected")
        return data

    def _message(self):
        buf = bytearray()
        while True:
            tag, size = self._read(2)
            opcode = tag & 15
            if tag & 112 or size & 128 or opcode not in (0, 1, 9, 10):
                raise ConnectionError("Invalid or closed CDP socket")
            if size >= 126:
                size = int.from_bytes(self._read(2 if size == 126 else 8), "big")
            if len(buf)+size > 32*1024*1024:
                raise ValueError("CDP response too large")
            chunk = self._read(size)
            if opcode in (9, 10):
                if opcode == 9:
                    self._send(chunk, 10)
                continue
            buf.extend(chunk)
            if tag & 128:
                return json.loads(buf)

    def call(self, method, **params):
        self.seq += 1
        self._send(json.dumps(dict(id=self.seq, method=method, params=params)).encode())
        while True:
            message = self._message()
            if message.get("id") == self.seq:
                if "error" in message or "exceptionDetails" in message.get("result", {}):
                    raise ValueError(f"Chrome failed to execute {method}")
                return message["result"]

    def evaluate(self, expression):
        return self.call("Runtime.evaluate", expression=expression, returnByValue=True)["result"].get("value")


def _connect(process, log, uri):
    limit = time.monotonic()+20
    while time.monotonic() < limit and process.poll() is None:
        with log.open("rb") as fp:
            match = re.search(rb"DevTools listening on ws://127\.0\.0\.1:(\d+)/", fp.read(65536))
        if match:
            port = int(match[1])
            client = HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                client.request("GET", "/json/list")
                pages = json.loads(client.getresponse().read(1024*1024))
            finally:
                client.close()
            for page in pages:
                if page.get("type") == "page" and page.get("url") == uri:
                    return _CDP(page["webSocketDebuggerUrl"], port)
        time.sleep(.05)
    raise RuntimeError("Chrome could not open the isolated preview within 20 seconds")


@contextmanager
def _browser(executable, html, canvas):
    with tempfile.TemporaryDirectory(prefix="canvas-") as temp:
        log = Path(temp) / "chrome.log"
        uri = html.as_uri() + "#capture"
        args = [executable, "--headless=new", "--remote-debugging-port=0",
                "--remote-debugging-address=127.0.0.1", f"--user-data-dir={temp}/profile",
                "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
                "--disable-sync", "--disable-extensions", "--mute-audio", "--hide-scrollbars",
                "--disable-component-update", "--disable-default-apps", "--disable-gpu",
                "--host-resolver-rules=MAP * ~NOTFOUND", uri]
        with log.open("xb") as err:
            process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
        page = None
        try:
            page = _connect(process, log, uri)
            page.call("Emulation.setDeviceMetricsOverride", **canvas, deviceScaleFactor=1, mobile=False)
            for _ in range(400):
                if page.evaluate("window.__imageError"):
                    raise ValueError("Browser could not decode a product image")
                if page.evaluate("typeof window.__renderSceneFrame === 'function' && document.readyState === 'complete'"):
                    break
                time.sleep(.05)
            else:
                raise RuntimeError("Canvas scene script failed to initialize")
            yield page
        finally:
            if page:
                page.close()
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def _verify(path, canvas, fps, count):
    digest = timeline.sha256(path)
    _, actual, _, pts, duration = timeline._video(path, digest)
    if (actual != canvas or len(pts) != count or duration != count / fps
            or any(abs(t - i/fps) > Fraction(1, 1000000) for i, t in enumerate(pts))):
        raise ValueError(f"Canvas shot dimensions, frame count or PTS mismatch: {path.name}")
    # ffmpeg decodes every frame. The downscaled luminance grid bounds memory
    # even at the maximum timeline length (72,000 frames).
    pixels = subprocess.check_output(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
         "-format_whitelist", "mov", "-i", path, "-map", "0:v:0", "-vf", "scale=32:18",
         "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"], timeout=600)
    stride = 32*18
    if len(pixels) != count*stride or any(max(pixels[i:i+stride]) <= 12
                                          for i in range(0, len(pixels), stride)):
        raise ValueError("Empty or black canvas frame")
    return digest


def _encode_shot(page, index, count, fps, path):
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-xerror", "-f", "image2pipe",
               "-vcodec", "mjpeg", "-framerate", f"{fps.numerator}/{fps.denominator}",
               "-i", "pipe:0", "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "17",
               "-pix_fmt", "yuv420p", "-video_track_timescale", str(fps.numerator), path]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        try:
            for frame in range(count):
                if page.evaluate(f"window.__renderSceneFrame({index},{frame},{count})") != "ok":
                    raise ValueError("Canvas did not acknowledge frame")
                result = page.call("Page.captureScreenshot", format="jpeg", quality=92)
                jpeg = base64.b64decode(result["data"], validate=True)
                if not jpeg.startswith(b"\xff\xd8"):
                    raise ValueError("Invalid browser screenshot")
                encoder.stdin.write(jpeg)
            encoder.stdin.close()
            if encoder.wait(timeout=120):
                raise RuntimeError(f"FFmpeg failed to encode {path.name}")
        finally:
            if encoder.poll() is None:
                encoder.kill()


def _external_shot(scene, count, fps, items, spans):
    visual = scene["visual"]
    key = visual["asset_id"]
    item = items.get(key)
    if not item or item["kind"] != "video" or item["rights_status"] != "verified":
        raise ValueError(f"Missing or unverified external video: {key}")
    offset = visual.get("clip_in_us", 0)
    # _base_ledger already verified file digests. Probe a shared clip only once.
    if key not in spans:
        try:
            spans[key] = timeline._stock_span(timeline._local(item["path"]), item["sha256"])
        except (KeyError, StopIteration, subprocess.SubprocessError, ZeroDivisionError) as exc:
            raise ValueError(f"Invalid external video: {key}") from exc
    if spans[key] < Fraction(offset, timeline.US) + count / fps:
        raise ValueError(f"External clip too short for scene {scene['id']}")
    return dict(scene_id=scene["id"], kind="external_clip", asset_id=key, clip_in_us=offset,
                frame_count=count, path=item["path"], sha256=item["sha256"])


def render_animated_scenes(spec: dict, frame_counts: list[int], out_dir: Path | str, *,
                           base_assets: Path | str | None = None,
                           reuse_from: Path | str | None = None) -> dict:
    assets = _base_ledger(base_assets)
    preview = _preview(spec, frame_counts, assets)
    folder = timeline.safe_path(out_dir)
    if folder.exists():
        raise FileExistsError(folder)
    rel = folder.relative_to(Path.cwd())
    old = shot_cache.previous(reuse_from, folder)
    items = timeline._by_id(assets["items"])
    scenes = spec["scenes"]
    ids = {i: "anim_" + s["id"] for i, s in enumerate(scenes) if s["visual"]["kind"] != "external_clip"}
    if set(ids.values()).intersection(items) or len(items)+len(ids) > 200:
        raise ValueError("Duplicate animation asset id or full ledger")
    settings = _settings(spec)
    canvas, rate = settings["canvas"], settings["fps"]
    fps = Fraction(rate["num"], rate["den"])
    spans = {}
    shots = {i: _external_shot(scene, frame_counts[i], fps, items, spans)
             for i, scene in enumerate(scenes) if i not in ids}
    executable = find_browser() if ids else None
    if ids and (not executable or not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe"))):
        raise ValueError("Offline animation requires Chrome/Chromium/Edge and FFmpeg with FFprobe")
    renderer_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    folder.parent.mkdir(parents=True, exist_ok=True)
    # Stage on the same filesystem. Only the completed directory becomes visible.
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".canvas-") as tmp:
        stage = Path(tmp) / "output"
        stage.mkdir()
        html = stage / "scenes_preview.html"
        html.write_text(preview, encoding="utf-8")
        pending = {}
        for i in ids:
            count, visual = frame_counts[i], scenes[i]["visual"]
            path = stage / f"shot-{i+1:04d}.mp4"
            key = shot_cache.cache_key(settings, visual, i, len(scenes), count, items,
                                       renderer_sha, executable)
            cached = shot_cache.restore(old.get(i), key, path, canvas, fps, count, i, visual, _verify)
            pending[i] = (path, key, cached)
        # Preserve original indices even if only a single scene needs rendering.
        misses = {i for i, (_, _, cached) in pending.items() if cached is None}
        with (_browser(executable, html, canvas) if misses else nullcontext()) as page:
            for i, (path, key, cached) in pending.items():
                count, scene = frame_counts[i], scenes[i]
                if cached is None:
                    _encode_shot(page, i, count, fps, path)
                    digest = _verify(path, canvas, fps, count)
                else:
                    digest = cached["sha256"]
                row = dict(id=ids[i], kind="video", source="local-canvas", rights_status="verified",
                           path=(rel / path.name).as_posix(), sha256=digest)
                assets["items"].append(row)
                shot = dict(row, scene_id=scene["id"], frame_count=count, cache_key=key,
                            reused=cached is not None,
                            overflow_warnings=cached["overflow_warnings"] if cached else [])
                if scene["visual"]["kind"] == "product_showcase":
                    style = cached["frame_style"] if cached else page.evaluate(f"window.__frameStyles[{i}]")
                    if style not in ("glass_card", "seamless_dark"):
                        raise ValueError("Missing product frame style")
                    shot.update(frame_style=style, image_asset_id=scene["visual"]["image_asset_id"])
                shots[i] = shot
            if misses:
                for warning in json.loads(page.evaluate("JSON.stringify(window.__overflowWarnings || [])")):
                    if warning["scene_index"] in misses:
                        shots[warning["scene_index"]]["overflow_warnings"].append(warning)
        ordered = [shots[i] for i in range(len(scenes))]
        warnings = [w for shot in ordered for w in shot.get("overflow_warnings", [])]
        reuse = [dict(scene_id=shot["scene_id"], kind="canvas" if i in ids else "external_clip",
                      reused=shot.get("reused", False), cache_key=shot.get("cache_key"))
                 for i, shot in enumerate(ordered)]
        timeline._check("assets", assets)
        timeline._write(stage / "assets.json", assets)
        report = dict(schema_version=1, status="ok", canvas=canvas, fps=rate, shots=ordered,
                      reuse=reuse, overflow_warnings=warnings,
                      preview=(rel / html.name).as_posix(), preview_sha256=timeline.sha256(html),
                      assets=(rel / "assets.json").as_posix(), receipt=(rel / "receipt.json").as_posix())
        timeline._write(stage / "receipt.json", report)
        if timeline.safe_path(folder).exists():
            raise FileExistsError(folder)
        stage.rename(folder)
    return report


_DRAW = r'''
function drawVisual(v,p) {
  const portrait=H>W;
  const tau = 2*Math.PI;
  const n2 = n => String(n).padStart(2,"0");
  const enter = (i,n,d=.32) => ease((p-.54*i/Math.max(1,n-1))/d);
  const spring = x => {
    x=clamp(x);
    return 1-Math.cos(10*x)*Math.exp(-6*x)*(1-x);
  };
  const glass = (x,y,w,h,r,a) => {
    const g=c.createLinearGradient(x,y,x+w,y+h);
    g.addColorStop(0,alpha(ink,.105+.04*a));
    g.addColorStop(.54,alpha(ink,.035));
    g.addColorStop(1,alpha(accent,.035+.09*a));
    box(x,y,w,h,r,g,alpha(ink,.14));
    if(a>0) {
      c.save();
      c.shadowBlur=18*a;
      c.shadowColor=alpha(accent,.4);
      box(x,y,w,h,r,"transparent",alpha(accent,.74*a),1.6);
      c.restore();
    }
  };
  const glow = (x,y,r,a) => {
    const g=c.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,alpha(accent,a));
    g.addColorStop(1,alpha(accent,0));
    circle(x,y,r,g);
  };
  const title = () => {
    const a=ease(p/.18);
    if(portrait){
      box(43,150,5,39*a+1,2,accent);
      text(v.heading,68+12*(1-a),170,40,ink,750,"left",590,sans,"heading");
      return;
    }
    box(72,117,5,39*a+1,2,accent);
    text(v.heading,97+18*(1-a),137,42,ink,750,"left",1090);
  };
  const tick = (x,y,r,t,len,color,w=1) => {
    const dx=Math.cos(t), dy=Math.sin(t);
    line(x+r*dx,y+r*dy,x+(r+len)*dx,y+(r+len)*dy,color,w);
  };
  c.save();
  c.beginPath();
  if(portrait)c.rect(30,125,660,866);
  else c.rect(68,100,1144,460);
  c.clip();
  if(v.kind==="external_clip"){
    const x=portrait?360:640,y=portrait?540:322;
    glass(x-283,y-125,566,250,24,.47);
    circle(x,y-51,31,alpha(accent,.1),accent,1.5);
    c.beginPath();c.moveTo(x-7,y-64);c.lineTo(x+13,y-51);c.lineTo(x-7,y-38);paint(accent);
    text("外部视频 · 预览占位",x,y+19,26,ink,620,"center",514);
    text(v.asset_id,x,y+66,19,muted,500,"center",514,mono,"asset_id");
  } else if(portrait && v.kind==="kinetic_hero"){
    const cy=346;
    glow(360,cy,211,.19);
    c.save();c.translate(360,cy);c.rotate(.47*p);
    for(let i=0;i<96;i++)tick(0,0,170,tau*i/96,i%8?5:15,alpha(accent,i%8?.28:.8),1.5);
    for(let i=0;i<4;i++){
      const r=(72+i*26)*(.83+.17*ease(p/.43)),t=i*1.76+(i%2?-1:1)*p*3;
      circle(0,0,r,null,alpha(ink,.13));
      c.beginPath();c.arc(0,0,r,t,t+(.62+i*.4)*ease(p/.45));paint(null,alpha(accent,.83-i*.12),3);
      glow(r*Math.cos(t),r*Math.sin(t),20,.53);
      circle(r*Math.cos(t),r*Math.sin(t),4,ink);
    }
    for(let j=0;j<8;j++)tick(0,0,7,j*tau/8, j%2?16:38,accent,3);
    c.restore();
    if(v.eyebrow)text(v.eyebrow,360,570,21,accent,600,"center",592,mono,"eyebrow");
    const shine=c.createLinearGradient(58,0,662,0),k=clamp((p-.09)/.7);
    for(const [at,color] of [[0,ink],[clamp(k-.18),ink],[k,accent],[clamp(k+.18),ink],[1,ink]])
      shine.addColorStop(at,color);
    text(v.headline,360,642+16*(1-ease(p/.32)),66,shine,810,"center",612,sans,"headline");
    if(v.subheadline)wrap(v.subheadline,64,718,592,25,muted,3,"subheadline");
    (v.badges||[]).forEach((s,i)=>{
      const a=spring((p-.22-i*.075)/.31),x=64+(i%2)*306,y=842+Math.floor(i/2)*60+16*(1-a);
      c.save();c.globalAlpha=clamp(a);
      box(x,y,286,46,23,alpha(accent,.08),alpha(accent,.34));
      circle(x+21,y+23,4,accent);
      text(s,x+39,y+23,19,ink,550,"left",226,sans,"badges["+i+"]");c.restore();
    });
  } else if(portrait && v.kind==="flow_diagram"){
    title();
    const n=v.nodes.length,gap=Math.min(209,602/(n-1));
    const ys=v.nodes.map((_,j)=>590+(j-(n-1)/2)*gap);
    const occupied=[[],[]];
    const edges=v.edges||v.nodes.slice(1).map((node,j)=>({from:v.nodes[j].id,to:node.id}));
    // Each edge gets its own lane and label row outside the node column.
    edges.forEach((e,i)=>{
      const a=v.nodes.findIndex(d=>d.id===e.from),b=v.nodes.findIndex(d=>d.id===e.to);
      if(a<0||b<0||a===b)return;
      const k=ease((p-.04-.31*i/edges.length)/.32);
      const direct=Math.abs(a-b)===1&&!e.label,sign=Math.sign(b-a);
      const side=i%2?1:-1,edge=360+side*154,lane=360+side*(174+10*Math.floor(i/2));
      const pos=t=>direct?[360,ys[a]+53*sign+(ys[b]-ys[a]-106*sign)*t]:
        [edge+(lane-edge)*Math.min(1,8*t,8*(1-t)),ys[a]+(ys[b]-ys[a])*clamp((t-.125)/.75)];
      for(const end of [1,k]){
        c.beginPath();c.moveTo(...pos(0));
        for(let j=1;j<=32;j++)c.lineTo(...pos(j*end/32));
        paint(null,end===1&&k<1?alpha(ink,.17):accent,2);
      }
      if(k>.95){
        const angle=direct?-sign*Math.PI/2:side<0?Math.PI:0;
        for(const d of [-.5,.5])tick(...pos(1),0,angle+d,9,accent,2);
      }
      const t=(p*3.4+i*.37)%1;
      if(t<k){const [x,y]=pos(t);glow(x,y,18,.7);circle(x,y,3.8,ink);}
      if(e.label){
        const x=360+side*235,y=(ys[a]+ys[b])/2;
        const used=occupied[i%2];
        const ly=[0,-44,44,-88,88].map(delta=>y+delta).find(z=>used.every(old=>Math.abs(z-old)>=40));
        used.push(ly);
        line(lane,y,x,ly,alpha(accent,.55));
        box(x-77,ly-17,154,34,16,paper,alpha(accent,.35));
        text(e.label,x,ly,17,accent,550,"center",134,sans,"edges["+i+"].label");
      }
    });
    v.nodes.forEach((d,i)=>{
      const a=enter(i,n,.29),y=ys[i],active=clamp(1-Math.abs(p*n-i-.5));
      c.save();c.globalAlpha=.22+.78*a;
      glass(206,y-53,308,106,17,active*(.83+.17*Math.cos(tau*p*4)));
      text(n2(i+1),222,y,17,accent,550,"left",34,mono);
      text(d.label,267,y-(d.detail?16:0),24,ink,680,"left",228,sans,"nodes["+i+"].label");
      if(d.detail)text(d.detail,267,y+19,18,muted,500,"left",228,sans,"nodes["+i+"].detail");
      c.restore();
    });
  } else if(portrait && v.kind==="concept_cards"){
    title();
    const n=v.cards.length,step=Math.min(267,742/n);
    v.cards.forEach((d,i)=>{
      const a=spring((p-.05-.36*i/(n-1))/.42);
      const h=step-18,y=596+(i-(n-1)/2)*step-h/2+19*(1-a);
      const focus=clamp(1-Math.abs(clamp((p-.12)/.8)*(n-1)-i));
      c.save();c.globalAlpha=clamp(a);
      glass(48,y,624,h,21,focus);
      glow(100,y+51,55,focus*.21);
      circle(101,y+48,24,alpha(accent,.12),alpha(accent,.42));
      text(n2(i+1),101,y+48,17,accent,570,"center",38,mono);
      text(d.title,148,y+47,30,ink,710,"left",d.tag?306:482,sans,"cards["+i+"].title");
      if(d.tag)text(d.tag,646,y+47,17,accent,620,"right",175,mono,"cards["+i+"].tag");
      wrap(d.body,80,y+86,556,21,muted,Math.floor((h-93)/29),"cards["+i+"].body");
      c.restore();
    });
  } else if(portrait && v.kind==="timeline_steps"){
    title();
    const n=v.steps.length,gap=Math.min(222,592/(n-1)),a=ease(p/.91);
    const top=599-gap*(n-1)/2;
    line(84,top,84,top+gap*(n-1),alpha(ink,.2),3);
    line(84,top,84,top+gap*(n-1)*a,accent,4);
    v.steps.forEach((d,i)=>{
      const t=ease((a*(n-1)-i+.28)/.37),y=top+gap*i;
      glow(84,y,44,.29*t);circle(84,y,16,paper,alpha(accent,.3+.7*t),2);
      circle(84,y,5+4*t,t>.3?accent:muted);
      c.save();c.globalAlpha=.3+.7*t;
      text(d.step||n2(i+1),135,y-40,18,accent,550,"left",513,mono,"steps["+i+"].step");
      text(d.title,135,y-2,30,ink,700,"left",513,sans,"steps["+i+"].title");
      if(d.detail)text(d.detail,135,y+40,20,muted,500,"left",513,sans,"steps["+i+"].detail");
      c.restore();
    });
  } else if(portrait && v.kind==="metric_chart"){
    title();
    const n=v.metrics.length,max=Math.max(...v.metrics.map(d=>d.value)),gap=Math.min(185,727/n);
    v.metrics.forEach((d,i)=>{
      const t=ease((p-.31*i/(n-1))/.57),y=586+gap*(i-(n-1)/2);
      text(d.label,63,y-22,23,ink,560,"left",302,sans,"metrics["+i+"].label");
      const formatted=t>=.999&&d.display_value;
      const val=formatted||(d.value*t).toLocaleString("en-US",{maximumFractionDigits:2})+(d.unit||"");
      text(val,657,y-22,31,accent,700,"right",271,mono,"metrics["+i+"]."+(formatted?"display_value":"value"));
      box(63,y+14,594,22,11,alpha(ink,.085));
      const w=594*(d.value/max)*t;
      if(w>1){
        const g=c.createLinearGradient(63,0,657,0);
        g.addColorStop(0,alpha(secondary,.5));g.addColorStop(1,accent);
        box(63,y+14,w,22,Math.min(11,w/2),g);glow(63+w,y+25,28,.26);
      }
    });
  } else if(v.kind==="kinetic_hero") {
    const x=983,y=323,a=ease(p/.46);
    glow(x,y,225,.19);
    c.save();
    c.translate(x,y);
    c.rotate(.45*p);
    for(let i=0;i<96;i++) {
      const major=i%8===0;
      tick(0,0,178,tau*i/96,major?13:5,
           alpha(accent,major ? .8 : .28),major?2:1);
    }
    for(let j=0;j<4;j++) {
      const r=(74+j*30)*(.78+.22*a);
      circle(0,0,r,"transparent",alpha(ink,.12),1);
      const t=j*1.91+(j%2?1:-1)*p*2.4;
      c.beginPath();
      c.arc(0,0,r,t,t+a*(.68+j*.32));
      c.strokeStyle=alpha(accent,.76-j*.1);
      c.lineWidth=j===2?4:1.6;
      c.stroke();
      const dx=r*Math.cos(t),dy=r*Math.sin(t);
      glow(dx,dy,18,.4);
      circle(dx,dy,3+j*.4,ink);
    }
    c.rotate(-.75*p);
    for(let i=0;i<8;i++) tick(0,0,5,tau*i/8,i%2?19:39,accent,3);
    circle(0,0,6,ink);
    c.restore();
    if(v.eyebrow) {
      line(78,172,78+46*a,172,accent,3);
      text(v.eyebrow,143,172,20,accent,650,"left",593,mono);
    }
    const lift=1-ease(p/.32);
    const sweep=c.createLinearGradient(72,0,770,0);
    const k=clamp((p-.16)/.58);
    sweep.addColorStop(0,ink);
    sweep.addColorStop(Math.max(0,k-.15),ink);
    sweep.addColorStop(k,alpha(accent,.98));
    sweep.addColorStop(Math.min(1,k+.15),ink);
    sweep.addColorStop(1,ink);
    text(v.headline,75+22*lift,274+29*lift,preset==="kinetic_type"?96:83,
         sweep,820,"left",683);
    if(v.subheadline) {
      c.save();
      const sub=ease((p-.06)/.32);
      c.globalAlpha=sub;
      wrap(v.subheadline,80,349+15*(1-sub),663,25,muted,3);
      c.restore();
    }
    const badges=v.badges||[];
    const bw=Math.min(176,660/Math.max(1,badges.length)-10);
    badges.forEach((label,i)=>{
      const b=spring((p-.24-i*.075)/.32);
      const left=79+i*(bw+10),top=471+(1-b)*27;
      c.save();
      c.globalAlpha=clamp(b);
      box(left,top,bw,44,22,alpha(accent,.075),alpha(accent,.35));
      circle(left+19,top+22,3,accent);
      text(label,left+33,top+22,17,ink,550,"left",bw-45);
      c.restore();
    });
  } else if(v.kind==="flow_diagram") {
    title();
    const nodes=v.nodes,n=nodes.length,gap=n>3?44:70;
    const w=Math.min(280,(1112-gap*(n-1))/n);
    const span=w+gap,cy=351;
    const xs=nodes.map((_,i)=>640+(i-(n-1)/2)*span);
    const edges=v.edges||nodes.slice(1).map((node,i)=>({from:nodes[i].id,to:node.id}));
    edges.forEach((edge,i)=>{
      const u=nodes.findIndex(d=>d.id===edge.from);
      const z=nodes.findIndex(d=>d.id===edge.to);
      if(u<0||z<0||u===z) return;
      const dir=Math.sign(z-u), straight=Math.abs(z-u)===1&&!edge.label;
      const side=i%2?1:-1;
      const sx=xs[u]+(straight?dir*w/2:0),ex=xs[z]-(straight?dir*w/2:0);
      const sy=cy+(straight?0:side*67);
      const rise=straight?0:side*(57+13*(i%3));
      const at=t=>[sx+(ex-sx)*t,sy+4*rise*t*(1-t)];
      const amount=ease((p-.04-.33*i/edges.length)/.32);
      const path=(stop,col,lw)=>{
        c.beginPath();
        c.moveTo(sx,sy);
        for(let j=1;j<=40;j++) c.lineTo(...at(stop*j/40));
        c.strokeStyle=col;c.lineWidth=lw;c.stroke();
      };
      path(1,alpha(ink,.13),1.5);
      path(amount,alpha(accent,.68),2.2);
      if(amount>.95) {
        const angle=Math.atan2(-4*rise,ex-sx);
        for(const d of [-.5,.5]) tick(ex,sy,0,angle+Math.PI+d,9,accent,2);
      }
      const pos=(p*3.4+i*.37)%1;
      if(pos<amount) {
        const [x,y]=at(pos);
        glow(x,y,19,.66);
        circle(x,y,3.8,ink);
      }
      if(edge.label) {
        const [x,y]=at(.5);
        const lw=Math.min(158,Math.abs(ex-sx)*.8);
        box(x-lw/2,y-14,lw,28,13,paper,alpha(accent,.26));
        text(edge.label,x,y,15,accent,550,"center",lw-16);
      }
    });
    nodes.forEach((d,i)=>{
      const a=enter(i,n,.27),x=xs[i],y=cy+20*(1-a);
      const focus=clamp(1-Math.abs(p*(n-.05)-i-.42)*1.16);
      c.save();
      c.globalAlpha=.22+.78*a;
      c.translate(x,y);
      c.scale(.91+.09*a,.91+.09*a);
      glow(0,0,w*.66,focus*.15);
      glass(-w/2,-67,w,134,19,focus*(.83+.17*Math.sin(tau*p*5)));
      text(n2(i+1),0,-40,15,accent,600,"center",w-22,mono);
      text(d.label,0,d.detail?-3:10,26,ink,700,"center",w-24);
      if(d.detail) text(d.detail,0,35,16,muted,500,"center",w-20);
      c.restore();
    });
  } else if(v.kind==="concept_cards") {
    title();
    const n=v.cards.length,gap=20,w=(1128-gap*(n-1))/n;
    v.cards.forEach((d,i)=>{
      const a=spring((p-.08-.35*i/(n-1))/.42);
      const x=76+i*(w+gap),y=204+(1-a)*52;
      const focus=clamp(1-Math.abs(clamp((p-.12)/.8)*(n-1)-i));
      c.save();c.globalAlpha=clamp(a);
      glass(x,y,w,315,23,focus);
      glow(x+49,y+53,65,.1+focus*.15);
      box(x+24,y+25,52,52,15,alpha(accent,.11),alpha(accent,.28));
      c.save();c.translate(x+50,y+51);c.rotate(p*.5+i*.65);
      if(i%2===0) {
        for(let k=0;k<3;k++) circle((k-1)*7,0,10,"transparent",accent,1.8);
      } else {
        for(let k=0;k<3;k++) box(-11+k*3,-11+k*3,17,17,3,paper,accent,1.6);
      }
      c.restore();
      text(d.tag||n2(i+1),x+w-23,y+51,17,accent,600,"right",w-115,mono);
      text(d.title,x+25,y+125,31,ink,720,"left",w-50);
      line(x+25,y+157,x+w-25,y+157,alpha(ink,.14));
      wrap(d.body,x+25,y+183,w-50,21,muted,4);
      c.restore();
    });
  } else if(v.kind==="code_terminal") {
    title();
    const [x,y,w,h]=portrait?[42,240,636,681]:[104,183,1072,361];
    box(x,y,w,h,18,"#090F19",alpha(ink,.22));
    line(x,y+50,x+w,y+50,alpha(ink,.13));
    ["#FF756F","#FFD369","#54D894"].forEach((col,i)=>circle(x+27+i*23,y+25,6,col));
    text(v.window_title||"Terminal",portrait?360:640,y+25,17,muted,500,"center",portrait?389:760,mono);
    const n=v.lines.length,step=portrait?Math.min(91,589/n):Math.min(48,284/n),time=p*(n+.3);
    v.lines.forEach((d,i)=>{
      const a=clamp(time-i);
      if(a===0) return;
      const cmd=d.kind==="cmd",chars=Array.from(d.text);
      const count=cmd?Math.floor(chars.length*clamp(a/.79)):chars.length;
      const ty=y+(portrait?104:80)+i*step,tx=cmd?x+65:x+28;
      const size=Math.min(23,step*.66);
      c.save();
      c.font="500 "+size+"px "+mono;
      const full=c.measureText(d.text).width||1;
      const scale=Math.min(1,(x+w-tx-46)/full);
      if(scale<.72)overflow(d.text,"lines["+i+"].text");
      const str=chars.slice(0,count).join("");
      const len=c.measureText(str).width*scale;
      if(cmd) text("❯",x+29,ty,size,accent,650,"left",28,mono);
      else c.globalAlpha=ease(a/.62);
      text(str,tx,ty+(cmd?0:7*(1-ease(a/.62))),size*scale,
           d.kind==="comment"?muted:cmd?ink:accent,500,"left",portrait?x+w-tx-46:w-120,mono,
           portrait?"lines["+i+"].text":undefined);
      if(cmd&&time<i+1.02&&Math.floor(p*16)%2===0)
        box(tx+len+5,ty-11,10,23,1,accent);
      c.restore();
    });
  } else if(v.kind==="metric_chart") {
    title();
    const n=v.metrics.length,max=Math.max(...v.metrics.map(d=>d.value));
    v.metrics.forEach((d,i)=>{
      const t=ease((p-.31*i/(n-1))/.57);
      const y=195+(i+.5)*347/n,h=Math.min(32,165/n);
      text(d.label,78,y,23,ink,600,"left",216);
      box(319,y-h/2,651,h,h/2,alpha(ink,.07));
      const w=651*(d.value/max)*t;
      if(w>1) {
        const g=c.createLinearGradient(319,0,970,0);
        g.addColorStop(0,alpha(accent,.38));
        g.addColorStop(1,accent);
        box(319,y-h/2,w,h,Math.min(w,h)/2,g);
        glow(319+w-h/2,y,h,.21);
      }
      const val=t>=.999&&d.display_value?d.display_value:
        (d.value*t).toLocaleString("en-US",{maximumFractionDigits:2})+(d.unit||"");
      text(val,1196,y,29,accent,700,"right",202,mono);
    });
  } else if(v.kind==="product_showcase") {
    const img=productImages.get(v.image_asset_id);
    if(!img || !img.naturalWidth) throw new Error("Product image not decoded");
    const transparent=transparentCorners.has(v.image_asset_id);
    const style=v.frame_style||"auto";
    const tray=style==="glass_card" || (style==="auto"&&!transparent);
    recordFrameStyle(tray?"glass_card":"seamless_dark");
    const motion=v.motion||"float",ring=v.backdrop_ring||"spectrum";
    const badges=v.badges||[],tags=v.callouts||[];
    const top=portrait?(v.subheading?258:v.heading?209:138):(v.heading||v.subheading?179:108);
    const bottom=portrait?(badges.length?842:970):(badges.length?494:551);
    const cx=portrait?360:640,cy=(top+bottom)/2;
    if(portrait){
      if(v.heading)title();
      if(v.subheading)text(v.subheading,49,222,22,muted,500,"left",614,sans,"subheading");
    } else {
      if(v.heading) text(v.heading,74,136,41,ink,750,"left",v.subheading?615:1128);
      if(v.subheading) text(v.subheading,v.heading?1204:76,138,22,muted,500,
                            v.heading?"right":"left",v.heading?472:1120);
    }
    const maxProductWidth=portrait?(tags.length?258:555):(tags.length?480:732);
    const scale=Math.min(maxProductWidth/img.naturalWidth,(bottom-top-36)/img.naturalHeight)
                *(motion==="push_in" ? .84+.16*ease(p) : .93+.07*ease(p/.32));
    const w=img.naturalWidth*scale,h=img.naturalHeight*scale;
    const x=cx-w/2,y=cy-h/2+(motion==="float"?7*Math.sin(tau*p):0);
    const rad=portrait?Math.min(249,(bottom-top)*.375):(bottom-top)*.389;
    glow(cx,cy,rad*1.55,.19);
    if(ring!=="none"){
      c.save();c.translate(cx,cy);
      const rx=portrait?Math.min(254,Math.max(rad,w*.54+23)):Math.max(rad*1.36,w*.54+23);
      c.scale(rx/rad,1);
      circle(0,0,rad*.94,null,alpha(secondary,.22));
      circle(0,0,rad*1.08,null,alpha(accent,.13));
      if(ring==="orbit"){
        for(let j=0;j<3;j++){
          const t=j*tau/3+tau*p*(j===1?-.5:.72),r=rad*(.91+j*.085);
          c.beginPath();c.arc(0,0,r,t-1.42,t);
          c.lineWidth=1.45;c.strokeStyle=alpha(j===1?secondary:accent,.64);c.stroke();
          glow(r*Math.cos(t),r*Math.sin(t),13,.65);
          circle(r*Math.cos(t),r*Math.sin(t),2.9,ink);
        }
      } else {
        const samples=180;
        c.beginPath();
        for(let j=0;j<=samples;j++){
          const t=tau*j/samples;
          const amp=.48*Math.sin(7*t-9*p)+.31*Math.sin(15*t+14*p)+.21*Math.cos(29*t-17*p);
          if(ring==="waveform"){
            const r=rad*(1.045+.16*amp);
            c.lineTo(r*Math.cos(t),r*Math.sin(t));
          } else {
            const m=.5+.5*Math.sin(35*t+7*p);
            tick(0,0,rad*.955,t,4+rad*(.17*Math.abs(amp)+.072*m),
                 alpha(Math.cos(t-4*p)>0?accent:secondary,.34+.5*m),1.8);
          }
        }
        if(ring==="waveform"){c.strokeStyle=accent;c.lineWidth=2;c.stroke();}
      }
      c.restore();
    }
    c.save();c.translate(cx,y+h+8);c.scale(1,.058);
    const shade=c.createRadialGradient(0,0,0,0,0,Math.min(242,w*.58));
    shade.addColorStop(0,"rgba(0,0,0,.65)");shade.addColorStop(1,"rgba(0,0,0,0)");
    circle(0,0,Math.min(242,w*.58),shade);c.restore();
    if(tray) glass(x-9,y-9,w+18,h+18,23,.42);
    // Isolate the sheen so transparent pixels never brighten the background.
    const layer=document.createElement("canvas");
    const density=Math.min(3,Math.max(1,c.getTransform().a));
    layer.width=Math.ceil(w*density);layer.height=Math.ceil(h*density);
    const ctx=layer.getContext("2d");
    ctx.scale(layer.width/w,layer.height/h);
    ctx.imageSmoothingQuality="high";
    if(tray){
      ctx.beginPath();ctx.roundRect(0,0,w,h,Math.min(16,w/2,h/2));ctx.clip();
    }
    ctx.drawImage(img,0,0,w,h);
    ctx.globalCompositeOperation="source-atop";
    if(!transparent){
      ctx.save();ctx.scale(w,h);
      const vignette=ctx.createRadialGradient(.5,.48,.18,.5,.5,.69);
      vignette.addColorStop(0,alpha(paper,0));vignette.addColorStop(.68,alpha(paper,.13));
      vignette.addColorStop(1,alpha(paper,tray ? .61 : .96));
      ctx.fillStyle=vignette;ctx.fillRect(0,0,1,1);ctx.restore();
    }
    const shift=(-.6+2.4*clamp((p-.07)/.8))*w;
    const sweep=ctx.createLinearGradient(shift-w*.23,0,shift+w*.23,h*.16);
    sweep.addColorStop(0,alpha(ink,0));
    sweep.addColorStop(.45,alpha(ink,motion==="light_sweep" ? .32 : .14));
    sweep.addColorStop(1,alpha(ink,0));
    ctx.fillStyle=sweep;ctx.fillRect(0,0,w,h);
    if(!tray){c.shadowBlur=20;c.shadowOffsetY=9;c.shadowColor="rgba(0,0,0,.44)";}
    c.drawImage(layer,x,y,w,h);
    c.shadowBlur=0;c.shadowOffsetY=0;
    for(const left of [true,false]){
      const rows=tags.map((d,i)=>({d,i})).filter(({d})=>
        (d.side?d.side==="left":d.x<.5)===left).sort((a,b)=>a.d.y-b.d.y);
      const gap=Math.min(portrait?167:106,(bottom-top)/Math.max(1,rows.length));
      const anchorEdge=portrait?(left?207:513):
        (left?Math.max(320,Math.round(cx-w/2-58)):Math.min(960,Math.round(cx+w/2+58)));
      rows.forEach(({d,i},j)=>{
        const a=ease((p-.08-i*.095)/.25),sign=left?-1:1;
        const ty=cy+gap*(j-(rows.length-1)/2),tx=anchorEdge+sign*13*(1-a);
        const tagWidth=portrait?158:236;
        const bx=left?tx-tagWidth:tx,ax=x+d.x*w,ay=y+d.y*h;
        const knee=cx+sign*(w/2+(portrait?16:29)),tone=left?accent:secondary;
        c.save();c.globalAlpha=a;
        line(ax,ay,knee,ty,alpha(tone,.72),1.5);
        line(knee,ty,tx,ty,alpha(tone,.72),1.5);
        circle(ax,ay,7+3*Math.sin(tau*p*3+i),alpha(tone,.16),tone,1);
        circle(ax,ay,3,ink);
        glass(bx,ty-33,tagWidth,66,13,.3);
        const hasValue=d.value!==undefined;
        text(d.label,bx+17,ty-(hasValue?13:0),hasValue?16:21,hasValue?muted:ink,550,"left",
             tagWidth-35,sans,"callouts["+i+"].label");
        if(hasValue) text(String(d.value),bx+17,ty+12,22,tone,710,"left",tagWidth-35,sans,"callouts["+i+"].value");
        c.restore();
      });
    }
    const bw=portrait?278:Math.min(216,1096/Math.max(1,badges.length)-14);
    badges.forEach((s,i)=>{
      const a=ease((p-.22-i*.065)/.3);
      const bx=portrait?(i===badges.length-1 && i%2===0?360:210+300*(i%2)):cx+(i-(badges.length-1)/2)*(bw+14);
      const by=portrait?855+60*Math.floor(i/2):508;
      c.save();c.globalAlpha=a;
      box(bx-bw/2,by+8*(1-a),bw,40,20,alpha(accent,.075),alpha(accent,.34));
      text(s,bx,by+20+8*(1-a),18,ink,560,"center",bw-28,sans,"badges["+i+"]");c.restore();
    });
  } else if(v.kind==="acoustic_spec") {
    title();
    if(v.subheading) text(v.subheading,portrait?47:96,portrait?226:183,20,muted,480,"left",portrait?623:1086);
    const n=v.specs.length,cell=portrait?636/Math.min(n,2):1128/n;
    const base=v.subheading?214:192;
    v.specs.forEach((d,i)=>{
      const t=clamp((p-.12*i/Math.max(1,n-1))/.30);
      const a=ease(t),x=portrait?(n===3&&i===2?201:42+i%2*cell):76+i*cell;
      const row=portrait?278+Math.floor(i/2)*163+(n<3?68:0):base;
      const pulse=t>=1?.42+.14*Math.sin(tau*p*2+i):Math.exp(-((t-.94)**2)/.002)*Math.sin(t*Math.PI)*5;
      if(portrait)glass(x+6,row-6,cell-12,134,18,.24+pulse*.34);
      else if(i) line(x,base+8,x,base+106,alpha(ink,.18));
      glow(x+cell/2,row+52,100,pulse*.15);
      const raw=String(d.value).toLowerCase().split("e");
      const prec=d.decimals??Math.min(12,Math.max(0,(raw[0].split(".")[1]||"").length-Number(raw[1]||0)));
      const value=(d.prefix||"")+(d.value*a).toFixed(prec);
      const tone=i%2?secondary:accent;
      const space=cell-44;
      c.save();c.font="720 66px "+sans;
      const vw=c.measureText(value).width;
      c.font="550 23px "+sans;
      const uw=c.measureText(d.unit).width;
      const s=Math.min(1,space/(vw+uw+11)),left=x+(cell-(vw+uw+11)*s)/2;
      if(s<.72)overflow((d.prefix||"")+d.value+d.unit,"specs["+i+"].value");
      text(value,left,row+40,66*s,ink,720,"left",space,sans,"specs["+i+"].value");
      text(d.unit,left+(vw+11)*s,row+(portrait?40+14*s:54*s),23*s,tone,550,"left",space,sans,"specs["+i+"].unit");
      text(d.label,x+cell/2,row+92,19,muted,510,"center",space,sans,"specs["+i+"].label");
      c.restore();
    });
    const mode=v.visualizer||"morph_wave_to_fft";
    const blend=t=>mode==="dual_waveform"?0:mode==="fft_1_3_octave"?1:
      .5-.5*Math.cos(Math.PI*clamp((p-.19-.32*t)/.31));
    const morph=blend(.5);
    const phase=tau*p,mid=431;
    if(portrait){
      glass(48,604,624,354,22,.17);
      c.save();c.translate(72,756);c.scale(576/1074,1.83);c.translate(-103,-431);
    } else glass(76,base+128,1128,549-base-128,18,.13);
    for(let i=0;i<=4;i++) line(103,mid-62+i*31,1177,mid-62+i*31,alpha(ink,.075));
    function wave(t,k){
      return Math.sin(Math.PI*t)*(.54*Math.sin(tau*t*4+phase*2+k)+
             .29*Math.sin(tau*t*11-phase*3+.73*k)+.17*Math.cos(tau*t*17+phase*4+k));
    }
    for(let k=0;k<2;k++){
      c.save();
      const tone=k?secondary:accent;
      const waveColor=c.createLinearGradient(103,0,1177,0);
      for(let j=0;j<=31;j++)waveColor.addColorStop(j/31,alpha(tone,1-blend(j/31)));
      c.beginPath();
      for(let j=0;j<=540;j++){
        const t=j/540;
        c.lineTo(103+1074*t,mid+64*wave(t,k*1.73));
      }
      c.shadowBlur=11;c.shadowColor=tone;c.strokeStyle=waveColor;c.lineWidth=2.5;c.stroke();
      c.restore();
    }
    // The fixed phases illustrate a spectrum, never measurements of the device.
    for(let j=0;j<31;j++){
      const t=(j+.5)/31,x=103+1074*t;
      const energy=(.26+.74*Math.sin(Math.PI*t))*(.64+.22*Math.sin(phase*3+j*.74)
                   +.14*Math.cos(phase*5+j*17.17));
      const mix=blend(t),h=(5+118*energy)*mix+2;
      const y=(mid+64*wave(t,0))*(1-mix)+(mid+62-h)*mix;
      c.save();c.globalAlpha=mix;
      const g=c.createLinearGradient(x,y,x,y+h);
      g.addColorStop(0,accent);g.addColorStop(1,alpha(secondary,.34));
      box(x-10,y,20,h,Math.min(5,h/2),g);
      line(x-8,y-4,x+8,y-4,alpha(ink,.75),1.4);
      c.restore();
    }
    if(portrait)c.restore();
    text("动态示意 · 非实测数据",portrait?74:104,portrait?923:524,15,muted,510,"left",portrait?290:550);
    text(morph>.5?"1/3 OCTAVE":"DUAL WAVEFORM",portrait?645:1175,portrait?923:524,15,accent,600,"right",portrait?246:430,mono);
  } else if(v.kind==="timeline_steps") {
    title();
    const n=v.steps.length,w=1110/n,first=640-(n-1)*w/2;
    const y=342,a=ease(p/.91);
    line(first,y,first+(n-1)*w,y,alpha(ink,.18),3);
    line(first,y,first+a*(n-1)*w,y,accent,4);
    v.steps.forEach((d,i)=>{
      const x=first+i*w,side=i%2?1:-1;
      const t=ease((a*(n-1)-i+.23)/.33);
      const ty=y+side*67;
      line(x,y,x,ty-side*14,alpha(accent,.18+.6*t),1.5);
      glow(x,y,38,.34*t);
      circle(x,y,14,paper,alpha(accent,.25+.75*t),2);
      circle(x,y,4+4*t,t>.3?accent:muted);
      c.save();c.globalAlpha=.3+.7*t;
      text(d.step||n2(i+1),x,ty,17,accent,600,"center",w-15,mono);
      text(d.title,x,ty+side*36,25,ink,700,"center",w-14);
      if(d.detail) text(d.detail,x,ty+side*69,17,muted,500,"center",w-16);
      c.restore();
    });
  }
  c.restore();
}
'''

_HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Scene preview</title>
<style>
*{margin:0}body{display:grid;height:100vh;background:#070b12;place-items:center}
canvas{display:block;width:100vw;height:100vh;object-fit:contain}
</style></head><body><canvas></canvas>
<script id="composition" type="application/json">__CONFIG__</script>
<script>
"use strict";
const config = JSON.parse(document.getElementById("composition").textContent);
const canvas = document.querySelector("canvas");
const c = canvas.getContext("2d",{alpha:false});
const {width:W,height:H}=config.canvas;
canvas.width=W;canvas.height=H;
document.title=config.title;
const {preset,accent,secondary,customHaze,scenes,counts}=config;
const productImages=new Map(), transparentCorners=new Set();
window.__overflowWarnings=[];
window.__frameStyles=[];
let currentScene=0;
function recordFrameStyle(style){window.__frameStyles[currentScene]=style;}
const reported=new Set();
function overflow(str,fieldName){
  const v=scenes[currentScene];
  let element="text";
  if(str===config.title)element="title";
  else if(str===config.subtitle)element="subtitle";
  else for(const [field,value] of Object.entries(v)){
    if(value===str){element=field;break;}
    if(!Array.isArray(value))continue;
    const index=value.findIndex(a=>a===str || Object.values(a).includes(str));
    if(index>=0){
      const item=value[index];
      const name=typeof item==="object"?Object.keys(item).find(k=>item[k]===str):"";
      element=field+"["+index+"]"+(name?"."+name:"");
      break;
    }
  }
  // De-duplicate warnings at scene/element granularity, including animated counters.
  if(fieldName)element=fieldName;
  const id=currentScene+":"+element;
  if(reported.has(id))return;
  reported.add(id);
  window.__overflowWarnings.push({scene_index:currentScene,element,text:str});
}
const [paper,ink,muted,baseHaze,power] = {
  explainer_geometric:["#0A1825","#F4FBFF","#A6BBCB","#156F8D",3],
  product_launch:["#070B12","#F5FAFF","#9FB3C8","#0D3254",5],
  editorial_clean:["#201D1B","#FFF6E6","#CEC1AE","#985C3A",2],
  kinetic_type:["#201023","#FFF6F5","#E8BDCD","#C12553",7]
}[preset];
const haze = customHaze ? (secondary || accent) : baseHaze;
const hazeAlpha = customHaze ? .20 : .34;
const sans = '-apple-system, "SF Pro Display", "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif';
const mono = 'Menlo, Consolas, "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", monospace';
const clamp=x=>Math.min(1,Math.max(0,x));
const ease=x=>1-(1-clamp(x))**power;
function alpha(hex,a){
  const n=parseInt(hex.slice(1),16);
  return "rgba("+(n>>16)+","+((n>>8)&255)+","+(n&255)+","+clamp(a)+")";
}
function paint(fill,stroke,lw){
  if(fill){c.fillStyle=fill;c.fill();}
  if(stroke){c.strokeStyle=stroke;c.lineWidth=lw;c.stroke();}
}
function box(x,y,w,h,r,fill,stroke=null,lw=1){
  c.beginPath();c.roundRect(x,y,w,h,r);paint(fill,stroke,lw);
}
function circle(x,y,r,fill,stroke=null,lw=1){
  c.beginPath();c.arc(x,y,r,0,Math.PI*2);paint(fill,stroke,lw);
}
function line(x,y,u,v,color,lw=1){
  c.beginPath();c.moveTo(x,y);c.lineTo(u,v);paint(null,color,lw);
}
function text(str,x,y,size,color=ink,weight=600,align="left",maxWidth=1100,family=sans,field){
  c.save();
  c.font=weight+" "+size+"px "+family;
  const width=c.measureText(str).width;
  if(width>maxWidth/.72)overflow(str,field);
  if(width>maxWidth)c.font=weight+" "+size*maxWidth/width+"px "+family;
  c.textBaseline="middle";c.textAlign=align;c.fillStyle=color;
  c.fillText(str,x,y,maxWidth);
  c.restore();
}
function wrap(str,x,y,width,size,color,maxLines=3,field){
  c.save();c.font="500 "+size+"px "+sans;
  const tokens=str.match(/[A-Za-z0-9±+./–-]+|\s+|./gu)||[];
  const lines=[];let row="";
  for(const tok of tokens){
    if(!row && /^\s+$/.test(tok)) continue;
    if((row||field) && !/^\s+$/.test(tok) && c.measureText(row+tok).width>width) {
      if(c.measureText(tok).width<=width){
        lines.push(row.trimEnd());row=tok;continue;
      }
      for(const ch of tok){
        if(row && c.measureText(row+ch).width>width){lines.push(row.trimEnd());row="";}
        row+=ch;
      }
      continue;
    }
    row+=tok;
  }
  if(row.trim()) lines.push(row.trimEnd());
  if(lines.length>maxLines){
    overflow(str,field);
    let last=Array.from(lines[maxLines-1]);
    while(last.length && c.measureText(last.join("")+"…").width>width) last.pop();
    lines[maxLines-1]=last.join("")+"…";
  }
  lines.slice(0,maxLines).forEach((s,i)=>text(s,x,y+size*(.5+i*1.38),size,color,500,"left",width,sans,field));
  c.restore();
}
''' + _DRAW + r'''
function render(i,f,n){
  currentScene=i;
  const p=n===1?1:f/(n-1);
  c.setTransform(1,0,0,1,0,0);
  c.fillStyle=paper;c.fillRect(0,0,W,H);
  const x=W*(.75+.08*Math.cos(p*2)),y=H*.28,r=Math.max(W,H)*.61;
  const g=c.createRadialGradient(x,y,0,x,y,r);
  g.addColorStop(0,alpha(haze,hazeAlpha));g.addColorStop(1,alpha(paper,0));
  c.fillStyle=g;c.fillRect(0,0,W,H);
  const portrait=H>W,gridW=portrait?720:1280,gridH=portrait?1280:720;
  const s=Math.min(W/gridW,H/gridH);
  c.setTransform(s,0,0,s,(W-gridW*s)/2,(H-gridH*s)*.4);
  c.lineCap="round";
  if(preset==="explainer_geometric"||preset==="kinetic_type"){
    for(let j=0;j<gridW;j+=48)for(let k=0;k<gridH;k+=48)
      circle(j+16,k+24,1,alpha(ink,.105));
  }
  const pad=a=>String(a).padStart(2,"0");
  if(portrait){
    circle(49,53,6,accent);
    text(config.title,70,53,22,ink,650,"left",465,sans,"title");
    if(config.subtitle)text(config.subtitle,70,91,17,muted,450,"left",590,sans,"subtitle");
    text(pad(i+1)+" / "+pad(scenes.length),674,53,19,muted,550,"right",123,mono);
    line(44,116,676,116,alpha(ink,.14));
    drawVisual(scenes[i],p);
    const gap=5,width=(632-gap*(scenes.length-1))/scenes.length;
    scenes.forEach((_,j)=>{
      const left=44+j*(gap+width);
      box(left,1004,width,4,2,alpha(ink,.14));
      if(j<=i)box(left,1004,width*(j<i?1:p),4,2,accent);
    });
    return "ok";
  }
  circle(81,56,6,accent);
  text(config.title,103,56,21,ink,650,"left",540);
  if(config.subtitle)text(config.subtitle,665,56,17,muted,450,"left",374);
  text(pad(i+1)+" / "+pad(scenes.length),1205,56,19,muted,550,"right",138,mono);
  line(75,86,1205,86,alpha(ink,.14));
  drawVisual(scenes[i],p);
  const gap=6,width=(1130-gap*(scenes.length-1))/scenes.length;
  scenes.forEach((_,j)=>{
    const left=75+j*(gap+width);
    box(left,579,width,3,1.5,alpha(ink,.13));
    if(j<=i)box(left,579,width*(j<i?1:p),3,1.5,accent);
  });
  return "ok";
}
async function startPreview(){
  await Promise.all(Object.entries(config.images).map(async ([key,url])=>{
    const image=new Image();
    image.src=url;
    await image.decode();
    productImages.set(key,image);
    // Only sample the four outermost pixels, without rescaling the image.
    const sample=document.createElement("canvas");
    sample.width=sample.height=2;
    const ctx=sample.getContext("2d",{willReadFrequently:true});
    for(let y=0;y<2;y++)for(let x=0;x<2;x++)
      ctx.drawImage(image,x*(image.naturalWidth-1),y*(image.naturalHeight-1),1,1,x,y,1,1);
    const rgba=ctx.getImageData(0,0,2,2).data;
    if([3,7,11,15].every(i=>rgba[i]<16))transparentCorners.add(key);
  }));
  let playing=location.hash!=="#capture";
  window.__renderSceneFrame=(i,f,n)=>{
    playing=false;
    return render(i,f,n);
  };
  if(playing){
    const start=performance.now(),total=counts.reduce((a,b)=>a+b,0);
    function play(now){
      if(!playing)return;
      let f=Math.floor(Math.max(0,now-start)*config.fps.num/(1000*config.fps.den))%total,i=0;
      while(f>=counts[i])f-=counts[i++];
      render(i,f,counts[i]);
      requestAnimationFrame(play);
    }
    requestAnimationFrame(play);
  }
}
startPreview().catch(()=>{window.__imageError=true;document.title="Image decode failed";});
</script></body></html>
'''
