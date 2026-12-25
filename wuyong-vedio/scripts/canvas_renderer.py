"""Render a trusted offline canvas composition using a disposable browser profile."""
import base64
from contextlib import contextmanager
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
    if any(len(key) > 59 for key in scenes):
        raise ValueError("Scene id exceeds 59 characters after reserving the anim_ asset prefix")
    canvas = spec.get("canvas", {})
    fps = spec.get("fps", {"num": 30, "den": 1})
    if (any(type(v) is not int for v in (*canvas.values(), *fps.values()))
            or not 1 <= Fraction(fps["num"], fps["den"]) <= 120):
        raise ValueError("Expected integer dimensions and 1–120 fps")
    for scene in scenes.values():
        if type(scene.get("pause_ms", 0)) is not int:
            raise ValueError("Invalid pause_ms")
        v = scene["visual"]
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


def _preview(spec, frame_counts, assets):
    validate_spec(spec)
    fps = spec.get("fps", {"num": 30, "den": 1})
    if (not isinstance(frame_counts, list) or len(frame_counts) != len(spec["scenes"])
            or any(type(n) is not int or n < 1 for n in frame_counts)
            or sum(frame_counts)*fps["den"] > timeline.MAX_SECONDS*fps["num"]):
        raise ValueError("Invalid frame counts or duration exceeds 600 seconds")
    # Publish only picture data. Narration text, voice and instructions stay private.
    payload = dict(title=spec["title"], subtitle=spec.get("subtitle", ""), fps=fps,
                   canvas=spec.get("canvas", dict(width=1280, height=720)),
                   preset=spec.get("motion_preset", "explainer_geometric"),
                   accent=spec.get("brand_color", spec.get("accent", "#45E5C5")),
                   secondary=spec.get("secondary_accent", "#8FB5FF"),
                   customHaze=bool("brand_color" in spec or "secondary_accent" in spec),
                   counts=frame_counts,
                   images=_product_images(spec["scenes"], assets),
                   scenes=[scene["visual"] for scene in spec["scenes"]])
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


def render_animated_scenes(spec: dict, frame_counts: list[int], out_dir: Path | str, *,
                           base_assets: Path | str | None = None) -> dict:
    assets = _base_ledger(base_assets)
    preview = _preview(spec, frame_counts, assets)
    folder = timeline.safe_path(out_dir)
    if folder.exists():
        raise FileExistsError(folder)
    rel = folder.relative_to(Path.cwd())
    items = assets["items"]
    ids = ["anim_"+scene["id"] for scene in spec["scenes"]]
    if set(ids).intersection(timeline._by_id(items)) or len(items)+len(ids) > 200:
        raise ValueError("Duplicate animation asset id or full ledger")
    executable = find_browser()
    if not executable or not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        raise ValueError("Offline animation requires Chrome/Chromium/Edge and FFmpeg with FFprobe")
    canvas = spec.get("canvas", dict(width=1280, height=720))
    rate = spec.get("fps", dict(num=30, den=1))
    fps = Fraction(rate["num"], rate["den"])
    shots = []
    folder.parent.mkdir(parents=True, exist_ok=True)
    # Stage on the same filesystem. Only the completed directory becomes visible.
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".canvas-") as tmp:
        stage = Path(tmp) / "output"
        stage.mkdir()
        html = stage / "scenes_preview.html"
        html.write_text(preview, encoding="utf-8")
        with _browser(executable, html, canvas) as page:
            for i, count in enumerate(frame_counts):
                path = stage / f"shot-{i+1:04d}.mp4"
                _encode_shot(page, i, count, fps, path)
                digest = _verify(path, canvas, fps, count)
                row = dict(id=ids[i], kind="video", source="local-canvas", rights_status="verified",
                           path=(rel / path.name).as_posix(), sha256=digest)
                items.append(row)
                scene = spec["scenes"][i]
                shot = dict(row, scene_id=scene["id"], frame_count=count)
                if scene["visual"]["kind"] == "product_showcase":
                    style = page.evaluate(f"window.__frameStyles[{i}]")
                    if style not in ("glass_card", "seamless_dark"):
                        raise ValueError("Missing product frame style")
                    shot.update(frame_style=style, image_asset_id=scene["visual"]["image_asset_id"])
                shots.append(shot)
            warnings = json.loads(page.evaluate("JSON.stringify(window.__overflowWarnings || [])"))
        timeline._check("assets", assets)
        timeline._write(stage / "assets.json", assets)
        report = dict(schema_version=1, status="ok", canvas=canvas, fps=rate, shots=shots,
                      overflow_warnings=warnings,
                      preview=(rel / html.name).as_posix(), preview_sha256=timeline.sha256(html),
                      assets=(rel / "assets.json").as_posix(), receipt=(rel / "receipt.json").as_posix())
        timeline._write(stage / "receipt.json", report)
        if timeline.safe_path(folder).exists():
            raise FileExistsError(folder)
        stage.rename(folder)
    return report


_DRAW = r'''
function drawVisual(v,p) {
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
    box(72,117,5,39*a+1,2,accent);
    text(v.heading,97+18*(1-a),137,42,ink,750,"left",1090);
  };
  const tick = (x,y,r,t,len,color,w=1) => {
    const dx=Math.cos(t), dy=Math.sin(t);
    line(x+r*dx,y+r*dy,x+(r+len)*dx,y+(r+len)*dy,color,w);
  };
  c.save();
  c.beginPath();
  c.rect(68,100,1144,460);
  c.clip();
  if(v.kind==="kinetic_hero") {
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
    const x=104,y=183,w=1072,h=361;
    box(x,y,w,h,18,"#090F19",alpha(ink,.22));
    line(x,y+50,x+w,y+50,alpha(ink,.13));
    ["#FF756F","#FFD369","#54D894"].forEach((col,i)=>circle(x+27+i*23,y+25,6,col));
    text(v.window_title||"Terminal",640,y+25,17,muted,500,"center",760,mono);
    const n=v.lines.length,step=Math.min(48,284/n),time=p*(n+.3);
    v.lines.forEach((d,i)=>{
      const a=clamp(time-i);
      if(a===0) return;
      const cmd=d.kind==="cmd",chars=Array.from(d.text);
      const count=cmd?Math.floor(chars.length*clamp(a/.79)):chars.length;
      const ty=y+80+i*step,tx=cmd?x+65:x+28;
      const size=Math.min(23,step*.66);
      c.save();
      c.font="500 "+size+"px "+mono;
      const full=c.measureText(d.text).width||1;
      const scale=Math.min(1,(x+w-tx-46)/full);
      const str=chars.slice(0,count).join("");
      const len=c.measureText(str).width*scale;
      if(cmd) text("❯",x+29,ty,size,accent,650,"left",28,mono);
      else c.globalAlpha=ease(a/.62);
      text(str,tx,ty+(cmd?0:7*(1-ease(a/.62))),size*scale,
           d.kind==="comment"?muted:cmd?ink:accent,500,"left",w-120,mono);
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
    const top=v.heading||v.subheading?179:108, bottom=badges.length?494:551;
    const cx=640,cy=(top+bottom)/2;
    if(v.heading) text(v.heading,74,136,41,ink,750,"left",v.subheading?615:1128);
    if(v.subheading) text(v.subheading,v.heading?1204:76,138,22,muted,500,
                          v.heading?"right":"left",v.heading?472:1120);
    const scale=Math.min((tags.length?480:732)/img.naturalWidth,(bottom-top-36)/img.naturalHeight)
                *(motion==="push_in" ? .84+.16*ease(p) : .93+.07*ease(p/.32));
    const w=img.naturalWidth*scale,h=img.naturalHeight*scale;
    const x=cx-w/2,y=cy-h/2+(motion==="float"?7*Math.sin(tau*p):0);
    const rad=(bottom-top)*.389;
    glow(cx,cy,rad*1.55,.19);
    if(ring!=="none"){
      c.save();c.translate(cx,cy);
      const rx=Math.max(rad*1.36,w*.54+23);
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
      const gap=Math.min(106,(bottom-top)/Math.max(1,rows.length));
      const anchorEdge=left?Math.max(320,Math.round(cx-w/2-58)):Math.min(960,Math.round(cx+w/2+58));
      rows.forEach(({d,i},j)=>{
        const a=ease((p-.08-i*.095)/.25),sign=left?-1:1;
        const ty=cy+gap*(j-(rows.length-1)/2),tx=anchorEdge+sign*13*(1-a);
        const bx=left?tx-236:tx,ax=x+d.x*w,ay=y+d.y*h;
        const knee=cx+sign*(w/2+29),tone=left?accent:secondary;
        c.save();c.globalAlpha=a;
        line(ax,ay,knee,ty,alpha(tone,.72),1.5);
        line(knee,ty,tx,ty,alpha(tone,.72),1.5);
        circle(ax,ay,7+3*Math.sin(tau*p*3+i),alpha(tone,.16),tone,1);
        circle(ax,ay,3,ink);
        glass(bx,ty-33,236,66,13,.3);
        const hasValue=d.value!==undefined;
        text(d.label,bx+17,ty-(hasValue?13:0),hasValue?16:21,hasValue?muted:ink,550,"left",201);
        if(hasValue) text(String(d.value),bx+17,ty+12,22,tone,710,"left",201);
        c.restore();
      });
    }
    const bw=Math.min(216,1096/Math.max(1,badges.length)-14);
    badges.forEach((s,i)=>{
      const a=ease((p-.22-i*.065)/.3),bx=cx+(i-(badges.length-1)/2)*(bw+14);
      c.save();c.globalAlpha=a;
      box(bx-bw/2,508+8*(1-a),bw,40,20,alpha(accent,.075),alpha(accent,.34));
      text(s,bx,528+8*(1-a),18,ink,560,"center",bw-28);c.restore();
    });
  } else if(v.kind==="acoustic_spec") {
    title();
    if(v.subheading) text(v.subheading,96,183,20,muted,480,"left",1086);
    const n=v.specs.length,cell=1128/n;
    const base=v.subheading?214:192;
    v.specs.forEach((d,i)=>{
      const t=clamp((p-.12*i/Math.max(1,n-1))/.30);
      const a=ease(t),x=76+i*cell;
      const pulse=t>=1?.42+.14*Math.sin(tau*p*2+i):Math.exp(-((t-.94)**2)/.002)*Math.sin(t*Math.PI)*5;
      if(i) line(x,base+8,x,base+106,alpha(ink,.18));
      glow(x+cell/2,base+52,100,pulse*.15);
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
      text(value,left,base+40,66*s,ink,720,"left",space);
      text(d.unit,left+(vw+11)*s,base+54*s,23*s,tone,550,"left",space);
      text(d.label,x+cell/2,base+92,19,muted,510,"center",space);
      c.restore();
    });
    const mode=v.visualizer||"morph_wave_to_fft";
    const blend=t=>mode==="dual_waveform"?0:mode==="fft_1_3_octave"?1:
      .5-.5*Math.cos(Math.PI*clamp((p-.19-.32*t)/.31));
    const morph=blend(.5);
    const phase=tau*p,mid=431;
    glass(76,base+128,1128,549-base-128,18,.13);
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
    text("动态示意 · 非实测数据",104,524,15,muted,510,"left",550);
    text(morph>.5?"1/3 OCTAVE":"DUAL WAVEFORM",1175,524,15,accent,600,"right",430,mono);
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
function text(str,x,y,size,color=ink,weight=600,align="left",maxWidth=1100,family=sans){
  c.save();
  c.font=weight+" "+size+"px "+family;
  const width=c.measureText(str).width;
  if(width>maxWidth/.72)overflow(str);
  if(width>maxWidth)c.font=weight+" "+size*maxWidth/width+"px "+family;
  c.textBaseline="middle";c.textAlign=align;c.fillStyle=color;
  c.fillText(str,x,y,maxWidth);
  c.restore();
}
function wrap(str,x,y,width,size,color,maxLines=3){
  c.save();c.font="500 "+size+"px "+sans;
  const tokens=str.match(/[A-Za-z0-9±+./–-]+|\s+|./gu)||[];
  const lines=[];let row="";
  for(const tok of tokens){
    if(!row && /^\s+$/.test(tok)) continue;
    if(row && !/^\s+$/.test(tok) && c.measureText(row+tok).width>width) {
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
    overflow(str);
    let last=Array.from(lines[maxLines-1]);
    while(last.length && c.measureText(last.join("")+"…").width>width) last.pop();
    lines[maxLines-1]=last.join("")+"…";
  }
  lines.slice(0,maxLines).forEach((s,i)=>text(s,x,y+size*(.5+i*1.38),size,color,500,"left",width));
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
  const s=Math.min(W/1280,H/720);
  c.setTransform(s,0,0,s,(W-1280*s)/2,(H-720*s)*.4);
  c.lineCap="round";
  if(preset==="explainer_geometric"||preset==="kinetic_type"){
    for(let j=0;j<1280;j+=48)for(let k=0;k<720;k+=48)
      circle(j+16,k+24,1,alpha(ink,.105));
  }
  const pad=a=>String(a).padStart(2,"0");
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
