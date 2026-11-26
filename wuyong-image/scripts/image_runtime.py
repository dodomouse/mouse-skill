#!/usr/bin/env python3
"""Real-backend image execution bridge and bounded artifact verification."""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import secrets
import stat
import struct
import sys
import urllib.error
import urllib.parse
import urllib.request
import zlib

sys.dont_write_bytecode = True
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_PROMPT_BYTES = 16 * 1024
MAX_REQUEST_BYTES = 128 * 1024
MAX_PIXELS = 16 * 1024 * 1024
SIZES = {"auto", "square", "landscape", "portrait", "tall"}
STYLES = {"anime", "cinematic", "realistic"}
FORMATS = {"PNG": {".png"}, "JPEG": {".jpg", ".jpeg"}, "WEBP": {".webp"}}
HOST_TOOLS = {"image_gen__imagegen", "image-generator", "mcp-imagegen"}
HOST_BACKENDS = {
    "codex": {"generate_tool": "image_gen__imagegen", "inspect_tool": "view_image"},
    "claude-code": {"generate_tool": "mcp_or_authorized_api", "inspect_tool": "Read"},
    "gemini": {"generate_tool": "image-generator", "inspect_tool": "read_file"},
}
API_BASE_URL = "https://api.openai.com/v1"
POLICY_ENGINE_PATH = (Path(__file__).absolute().parents[2] / "wuyong-task-wizard/internal-modules/"
                      "wuyong-policy-enforcer/scripts/policy_engine.py")
_POLICY_ENGINE = None


class ImageError(ValueError):
    pass


def stable(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def path_safe(path: Path, *, file: bool = False) -> Path:
    path = Path(os.path.abspath(path))
    for node in (path, *path.parents):
        if os.path.lexists(node):
            observed = node.lstat()
            if stat.S_ISLNK(observed.st_mode) or (getattr(observed, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
                raise ImageError("links and indirect paths are not supported")
    if file and not path.is_file():
        raise ImageError("a regular local file is required")
    return path


def in_workspace(workspace: Path, path: str | Path) -> Path:
    relative = Path(path)
    result = path_safe(relative if relative.is_absolute() else workspace / relative)
    if not result.is_relative_to(workspace):
        raise ImageError("image path must stay inside the authorized workspace")
    return result


def read_bytes(path: Path, limit: int = MAX_IMAGE_BYTES) -> bytes:
    path = path_safe(path, file=True)
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ImageError("input exceeds its byte budget")
    return data


def _png(data: bytes) -> dict:
    cursor = 8
    chunks = []
    compressed = bytearray()
    palette = b""
    transparency = b""
    while cursor < len(data):
        if len(chunks) >= 10000 or cursor + 12 > len(data):
            raise ImageError("invalid PNG chunk structure")
        length = struct.unpack(">I", data[cursor:cursor + 4])[0]
        kind = data[cursor + 4:cursor + 8]
        end = cursor + 12 + length
        if end > len(data):
            raise ImageError("truncated PNG chunk")
        payload = data[cursor + 8:end - 4]
        checksum = struct.unpack(">I", data[end - 4:end])[0]
        if binascii.crc32(kind + payload) & 0xffffffff != checksum:
            raise ImageError("PNG checksum mismatch")
        chunks.append(kind)
        if kind == b"IHDR":
            if len(chunks) != 1 or length != 13:
                raise ImageError("invalid PNG header")
            width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", payload)
        elif kind == b"PLTE":
            palette = payload
        elif kind == b"tRNS":
            transparency = payload
        elif kind == b"IDAT":
            compressed.extend(payload)
        elif kind == b"IEND":
            if length or end != len(data):
                raise ImageError("invalid PNG ending")
            break
        cursor = end
    if not chunks or chunks[0] != b"IHDR" or chunks[-1] != b"IEND" or not compressed:
        raise ImageError("incomplete PNG")
    if not 0 < width <= 8192 or not 0 < height <= 8192 or width * height > MAX_PIXELS:
        raise ImageError("image dimensions exceed the pixel budget")
    if depth != 8 or color not in {0, 2, 3, 4, 6} or compression or filtering or interlace:
        raise ImageError("PNG verifier supports noninterlaced 8-bit PNG only")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    stride = width * channels
    expected = (stride + 1) * height
    decoder = zlib.decompressobj()
    raw = decoder.decompress(bytes(compressed), expected + 1)
    if len(raw) != expected or not decoder.eof or decoder.unused_data:
        raise ImageError("invalid or oversized PNG pixel stream")
    if color == 3 and (not palette or len(palette) % 3 or len(palette) > 768):
        raise ImageError("invalid PNG palette")
    if transparency and ((color == 0 and len(transparency) != 2)
            or (color == 2 and len(transparency) != 6)
            or (color == 3 and len(transparency) > len(palette) // 3)
            or color in {4, 6}):
        raise ImageError("invalid PNG transparency chunk")
    alpha_needed = color in {4, 6} or bool(transparency)
    transparent_pixels = 0
    previous = bytearray(stride)
    for row in range(height):
        start = row * (stride + 1)
        filter_kind = raw[start]
        if filter_kind > 4:
            raise ImageError("invalid PNG row filter")
        if not alpha_needed and color != 3:
            continue
        values = bytearray(raw[start + 1:start + 1 + stride])
        if filter_kind:
            for index in range(stride):
                left = values[index - channels] if index >= channels else 0
                up = previous[index]
                corner = previous[index - channels] if index >= channels else 0
                if filter_kind == 1:
                    prediction = left
                elif filter_kind == 2:
                    prediction = up
                elif filter_kind == 3:
                    prediction = (left + up) // 2
                else:
                    p = left + up - corner
                    distances = (abs(p - left), abs(p - up), abs(p - corner))
                    prediction = (left, up, corner)[distances.index(min(distances))]
                values[index] = (values[index] + prediction) & 255
        if color in {4, 6}:
            transparent_pixels += sum(alpha < 255 for alpha in values[channels - 1::channels])
        elif color == 3:
            if any(index >= len(palette) // 3 for index in values):
                raise ImageError("PNG pixel refers to missing palette entry")
            transparent_pixels += sum(index < len(transparency) and transparency[index] < 255 for index in values)
        elif color == 0 and len(transparency) == 2:
            transparent_pixels += sum(value == struct.unpack(">H", transparency)[0] for value in values)
        elif color == 2 and len(transparency) == 6:
            target = struct.unpack(">HHH", transparency)
            transparent_pixels += sum(tuple(values[index:index + 3]) == target for index in range(0, stride, 3))
        previous = values
    return {"format": "PNG", "width": width, "height": height,
            "has_transparency": transparent_pixels > 0, "transparent_pixels": transparent_pixels,
            "decode_oracle": "PNG chunks, CRC and bounded deflate pixel stream"}


def image_info(data: bytes) -> dict:
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ImageError("empty or oversized image")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return _png(data)
    if not (data.startswith(b"\xff\xd8\xff") or (data.startswith(b"RIFF") and data[8:12] == b"WEBP")):
        raise ImageError("only actual PNG, JPEG or WebP images are accepted")
    try:
        from PIL import Image
    except ImportError as exc:
        raise ImageError("JPEG/WebP decoding requires an already installed Pillow; no dependency was installed") from exc
    with Image.open(io.BytesIO(data)) as candidate:
        width, height = candidate.size
        if width * height > MAX_PIXELS or max(width, height) > 8192:
            raise ImageError("image dimensions exceed the pixel budget")
        image_format = candidate.format
        if image_format not in {"JPEG", "WEBP"}:
            raise ImageError("image format does not match its signature")
        candidate.verify()
    with Image.open(io.BytesIO(data)) as candidate:
        candidate.load()
        transparent = candidate.convert("RGBA").getchannel("A").getextrema()[0] < 255
    return {"format": image_format, "width": width, "height": height,
            "has_transparency": transparent, "decode_oracle": "Pillow verify and pixel decode"}


def prepare(workspace, *, operation, prompt, output, references=(), transparent=False,
            size="auto", exact_size=None, style=None, tool="image_gen__imagegen") -> dict:
    workspace = path_safe(Path(workspace))
    if not workspace.is_dir():
        raise ImageError("workspace must be an existing directory")
    if operation not in {"generate", "edit"} or not isinstance(prompt, str) or not prompt.strip():
        raise ImageError("generate/edit and a nonempty prompt are required")
    if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES or "\x00" in prompt:
        raise ImageError("prompt exceeds its text budget")
    if type(transparent) is not bool or size not in SIZES or (style is not None and style not in STYLES):
        raise ImageError("invalid transparency, framing or style")
    if tool not in HOST_TOOLS:
        raise ImageError("unsupported Host image tool")
    if exact_size is not None:
        if not isinstance(exact_size, str) or not re.fullmatch(r"[1-9][0-9]{0,3}x[1-9][0-9]{0,3}", exact_size):
            raise ImageError("exact size must be WIDTHxHEIGHT")
        width, height = map(int, exact_size.split("x"))
        if max(width, height) > 8192 or width * height > MAX_PIXELS:
            raise ImageError("requested dimensions exceed the pixel budget")
    if len(references) > 5 or (operation == "edit" and not references):
        raise ImageError("edits require reference images; at most five are supported")
    target = in_workspace(workspace, output)
    if target.suffix.lower() not in {suffix for values in FORMATS.values() for suffix in values}:
        raise ImageError("output must have a PNG, JPEG or WebP extension")
    if transparent and target.suffix.lower() in {".jpg", ".jpeg"}:
        raise ImageError("JPEG cannot preserve requested transparency")
    if os.path.lexists(target):
        raise ImageError("output already exists; select a new filename")
    inputs = []
    for reference in references:
        path = in_workspace(workspace, reference)
        data = read_bytes(path)
        inputs.append({"path": str(path), "sha256": sha(data), "bytes": len(data), **image_info(data)})
    tool_prompt = prompt
    if size != "auto":
        tool_prompt += f"\nRequested framing: {size}."
    if style:
        tool_prompt += f"\nRequested visual style: {style}."
    if exact_size:
        tool_prompt += f"\nRequested pixel dimensions: {exact_size}; preserve these if the backend supports them."
    arguments = {"prompt": tool_prompt, "transparent_background": transparent}
    if inputs:
        arguments["referenced_image_paths"] = [item["path"] for item in inputs]
    request = {"schema_version": "wuyong-image-request/v1", "status": "prepared", "workspace": str(workspace),
               "operation": operation, "output": str(target), "references": inputs,
               "constraints": {"transparent": transparent, "framing": size, "exact_size": exact_size},
               "tool": tool, "tool_arguments": arguments,
               "host_backends": {host: dict(spec) for host, spec in HOST_BACKENDS.items()},
               "size_policy": "Host framing hint; exact dimensions are enforced only when explicitly requested",
               "completion": "request preparation is not image generation"}
    request["request_sha256"] = sha(stable(request))
    return request


def validate_request(request: dict) -> dict:
    if not isinstance(request, dict) or request.get("schema_version") != "wuyong-image-request/v1":
        raise ImageError("unsupported image request")
    payload = {key: value for key, value in request.items() if key != "request_sha256"}
    if sha(stable(payload)) != request.get("request_sha256"):
        raise ImageError("image request digest mismatch")
    workspace = path_safe(Path(request["workspace"]))
    if not workspace.is_dir() or request.get("tool") not in HOST_TOOLS or request.get("status") != "prepared":
        raise ImageError("invalid prepared Host request")
    if request.get("host_backends") != HOST_BACKENDS:
        raise ImageError("invalid prepared Host backends")
    if request.get("operation") not in {"generate", "edit"}:
        raise ImageError("invalid operation")
    references = request.get("references")
    arguments = request.get("tool_arguments")
    constraints = request.get("constraints")
    if not isinstance(references, list) or len(references) > 5 or (request["operation"] == "edit" and not references):
        raise ImageError("invalid reference collection")
    if not isinstance(arguments, dict) or set(arguments) != ({"prompt", "transparent_background", "referenced_image_paths"} if references else {"prompt", "transparent_background"}):
        raise ImageError("unexpected Host tool arguments")
    if (not isinstance(arguments["prompt"], str) or not arguments["prompt"].strip()
            or len(arguments["prompt"].encode("utf-8")) > MAX_PROMPT_BYTES + 1024 or "\x00" in arguments["prompt"]
            or type(arguments["transparent_background"]) is not bool
            or not isinstance(constraints, dict) or constraints.get("transparent") is not arguments["transparent_background"]):
        raise ImageError("invalid prompt or transparency constraint")
    if (set(constraints) != {"transparent", "framing", "exact_size"}
            or constraints["framing"] not in SIZES
            or (constraints["exact_size"] is not None and not isinstance(constraints["exact_size"], str))):
        raise ImageError("invalid image constraints")
    if constraints["exact_size"]:
        if not re.fullmatch(r"[1-9][0-9]{0,3}x[1-9][0-9]{0,3}", constraints["exact_size"]):
            raise ImageError("invalid exact-size constraint")
        width, height = map(int, constraints["exact_size"].split("x"))
        if max(width, height) > 8192 or width * height > MAX_PIXELS:
            raise ImageError("requested dimensions exceed the pixel budget")
    if references and arguments["referenced_image_paths"] != [item["path"] for item in references]:
        raise ImageError("reference list does not match Host arguments")
    for reference in references:
        path = in_workspace(workspace, reference["path"])
        data = read_bytes(path)
        if sha(data) != reference["sha256"]:
            raise ImageError("reference image changed after request preparation")
        info = image_info(data)
        if reference.get("bytes") != len(data) or any(reference.get(key) != value for key, value in info.items()):
            raise ImageError("reference image metadata does not match its contents")
    target = in_workspace(workspace, request["output"])
    if os.path.lexists(target):
        raise ImageError("output already exists; select a new filename")
    return request


def receive(request: dict, data: bytes, *, backend: str) -> dict:
    validate_request(request)
    if backend not in {"host-imagegen", "standard-image-api"}:
        raise ImageError("unknown image backend")
    info = image_info(data)
    target = in_workspace(Path(request["workspace"]), request["output"])
    if target.suffix.lower() not in FORMATS[info["format"]]:
        raise ImageError("actual image format does not match the output extension")
    if request["constraints"]["transparent"] != info["has_transparency"]:
        raise ImageError("actual pixel transparency does not meet the request")
    exact = request["constraints"]["exact_size"]
    if exact and exact != f"{info['width']}x{info['height']}":
        raise ImageError("actual image dimensions do not meet the exact-size constraint")
    if request["operation"] == "edit" and any(sha(data) == reference["sha256"] for reference in request["references"]):
        raise ImageError("backend returned an unchanged reference; edit is unverified")
    target.parent.mkdir(parents=True, exist_ok=True)
    path_safe(target.parent)
    with target.open("xb") as stream:
        stream.write(data)
    return {"schema_version": "wuyong-image-receipt/v1", "status": "artifact_verified", "backend": backend,
            "operation": request["operation"], "request_sha256": request["request_sha256"],
            "output": str(target), "sha256": sha(data), "bytes": len(data), **info,
            "reference_sha256": [item["sha256"] for item in request["references"]],
            "backend_call_identity": "caller-reported; not cryptographic Host attestation",
            "visual_quality": "unverified", "edit_semantic_preservation": "unverified",
            "completion_authority": "Wizard Verification Gate plus real Host call and visual inspection"}


def execute_host(request: dict, tool_call=None) -> dict:
    validate_request(request)
    if tool_call is None:
        return {"status": "unavailable", "reason": "Host image_gen callable is required; no image was generated"}
    result = tool_call(dict(request["tool_arguments"]))
    if not isinstance(result, dict):
        raise ImageError("Host must return a local image path or an image data URL")
    if isinstance(result.get("image_path"), str):
        data = read_bytes(Path(result["image_path"]))
    elif isinstance(result.get("image_url"), str) and result["image_url"].startswith("data:image/"):
        url = result["image_url"]
        if len(url) > MAX_IMAGE_BYTES * 4 // 3 + 1024 or ";base64," not in url:
            raise ImageError("invalid or oversized Host image data URL")
        data = base64.b64decode(url.split(";base64,", 1)[1], validate=True)
    else:
        raise ImageError("remote URL or prompt-only response is not a generated image artifact")
    return receive(request, data, backend="host-imagegen")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ImageError("Image API redirects are refused")


def get_policy_engine():
    """Load only the adjacent Wizard's canonical engine; never search cwd/PYTHONPATH.

    A host obtains AuthorizationContext from this same module object. A copied
    image runtime without its managed Wizard remains usable with the native Host
    backend, but cannot grant paid API authority to itself.
    """
    global _POLICY_ENGINE
    try:
        path = path_safe(POLICY_ENGINE_PATH, file=True)
        helper = path_safe(path.parent / "policy_path_security.py", file=True)
        if _POLICY_ENGINE is not None and Path(_POLICY_ENGINE.__file__).absolute() == path:
            return _POLICY_ENGINE
        for module in tuple(sys.modules.values()):
            filename = getattr(module, "__file__", None)
            if (isinstance(filename, str) and Path(filename).absolute() == path
                    and hasattr(module, "AuthorizationContext") and hasattr(module, "evaluate_trusted_policy_decision")):
                _POLICY_ENGINE = module
                return module
        existing_helper = sys.modules.get("policy_path_security")
        if existing_helper is not None and Path(getattr(existing_helper, "__file__", "")).absolute() != helper:
            return None  # Do not replace a foreign module or trust an import collision.
        if existing_helper is None:
            helper_loader = importlib.machinery.SourceFileLoader("policy_path_security", str(helper))
            helper_spec = importlib.util.spec_from_loader(helper_loader.name, helper_loader)
            helper_module = importlib.util.module_from_spec(helper_spec)
            source = helper_loader.get_source(helper_loader.name)
            if source is None:
                return None
            sys.modules[helper_loader.name] = helper_module
            try:
                exec(compile(source, str(helper), "exec"), helper_module.__dict__)
            except Exception:
                sys.modules.pop(helper_loader.name, None)
                raise
        name = "wuyong_image_canonical_policy_" + sha(str(path).encode("utf-8"))[:16]
        loader = importlib.machinery.SourceFileLoader(name, str(path))
        spec = importlib.util.spec_from_loader(name, loader)
        module = importlib.util.module_from_spec(spec)
        source = loader.get_source(name)
        if source is None:
            return None
        old_path = list(sys.path)
        sys.modules[name] = module  # dataclasses resolves its own defining module.
        try:
            exec(compile(source, str(path), "exec"), module.__dict__)
        except Exception:
            sys.modules.pop(name, None)
            raise
        finally:
            sys.path[:] = old_path
        _POLICY_ENGINE = module
        return module
    except (OSError, UnicodeError, ValueError, ImportError, AttributeError, TypeError, SyntaxError):
        return None


def _api_authorization(request: dict, model: str, endpoint: str, authorization_context) -> dict:
    engine = get_policy_engine()
    if engine is None:
        return {"status": "unavailable", "reason": "adjacent canonical Policy engine is unavailable; no request was sent"}
    if not isinstance(authorization_context, engine.AuthorizationContext):
        return {"status": "unavailable", "reason": "a same-process canonical AuthorizationContext is required; flags and JSON cannot authorize API cost"}
    policy_request = {
        "category": "external_cost", "action": "image_api_" + request["operation"],
        "parameters": {"action_type": "paid_external_service", "method": "POST", "url": endpoint,
                       "model": model, "request_sha256": request["request_sha256"]},
        "repository_root": request["workspace"], "target_paths": [request["output"]],
    }
    decision = engine.evaluate_trusted_policy_decision(policy_request, authorization_context)
    record = {"policy_request": policy_request, "policy_request_sha256": sha(stable(policy_request)),
              "decision": decision, "request_sha256": request["request_sha256"],
              "endpoint": endpoint, "model": model, "method": "POST"}
    if decision.get("decision") != "allow":
        return {"status": "unavailable", "reason": "canonical Policy did not allow this API action; no request was sent",
                "api_authorization": record}
    return {"status": "authorized", "api_authorization": record}


def execute_api(request: dict, *, model: str, base_url: str = API_BASE_URL,
                authorization_context=None, transport=None) -> dict:
    # Bind validation, Policy and transmitted payload to one immutable local view.
    request = json.loads(stable(request).decode("utf-8"))
    validate_request(request)
    if request["operation"] == "generate" and request["references"]:
        raise ImageError("Standard Image API generate cannot use reference images; prepare an edit request to send references, or use the native Host reference-guided backend")
    if base_url not in {API_BASE_URL, API_BASE_URL + "/"}:
        raise ImageError("Image API credentials are restricted to the fixed https://api.openai.com/v1 target")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}", model):
        raise ImageError("invalid image model identifier")
    endpoint = API_BASE_URL + ("/images/generations" if request["operation"] == "generate" else "/images/edits")
    authorization = _api_authorization(request, model, endpoint, authorization_context)
    if authorization["status"] != "authorized":
        return authorization
    token = os.environ.get("OPENAI_API_KEY")
    if not token:
        return {"status": "unavailable", "reason": "OPENAI_API_KEY is unavailable; no request was sent",
                "api_authorization": authorization["api_authorization"]}
    output_format = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp"}[Path(request["output"]).suffix.lower()]
    fields = {"model": model, "prompt": request["tool_arguments"]["prompt"], "n": "1",
              "output_format": output_format, "background": "transparent" if request["constraints"]["transparent"] else "opaque"}
    if request["constraints"]["exact_size"]:
        fields["size"] = request["constraints"]["exact_size"]
    headers = {"Authorization": "Bearer " + token}
    if request["operation"] == "generate":
        fields["n"] = 1
        body = stable(fields)
        headers["Content-Type"] = "application/json"
    else:
        boundary = "wuyong-image-" + secrets.token_hex(16)
        blocks = []
        for key, value in fields.items():
            blocks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode("utf-8"))
        for index, reference in enumerate(request["references"]):
            media = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}[reference["format"]]
            extension = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}[reference["format"]]
            reference_bytes = read_bytes(Path(reference["path"]))
            if sha(reference_bytes) != reference["sha256"]:
                raise ImageError("reference changed before the authorized API transmission")
            blocks.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="image[]"; filename="reference-{index}.{extension}"\r\nContent-Type: {media}\r\n\r\n'.encode("ascii"), reference_bytes, b"\r\n"])
        blocks.append(f"--{boundary}--\r\n".encode("ascii"))
        body = b"".join(blocks)
        headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
    http_request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
    opener = transport or urllib.request.build_opener(_NoRedirect()).open
    try:
        with opener(http_request, timeout=120) as response:
            payload = response.read(MAX_IMAGE_BYTES * 2 + 1)
        if len(payload) > MAX_IMAGE_BYTES * 2:
            raise ImageError("Image API response exceeds its byte budget")
        parsed = json.loads(payload.decode("utf-8"))
        encoded = parsed["data"][0]["b64_json"]
        if not isinstance(encoded, str) or len(encoded) > MAX_IMAGE_BYTES * 4 // 3 + 4:
            raise ImageError("invalid Image API data")
        data = base64.b64decode(encoded, validate=True)
    except (OSError, ValueError, KeyError, TypeError, IndexError, RecursionError):
        raise ImageError("Image API failed or outcome is unknown; no automatic retry and no response/token was logged") from None
    receipt = receive(request, data, backend="standard-image-api")
    receipt["api_authorization"] = authorization["api_authorization"]
    receipt["api_transport"] = "caller_supplied" if transport is not None else "urllib_https_no_redirect"
    return receipt


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_cli = commands.add_parser("prepare")
    prepare_cli.add_argument("--workspace", required=True)
    prepare_cli.add_argument("--operation", choices=("generate", "edit"), required=True)
    prepare_cli.add_argument("--prompt", required=True)
    prepare_cli.add_argument("--output", required=True)
    prepare_cli.add_argument("--reference", action="append", default=[])
    prepare_cli.add_argument("--transparent", action="store_true")
    prepare_cli.add_argument("--size", choices=sorted(SIZES), default="auto")
    prepare_cli.add_argument("--exact-size")
    prepare_cli.add_argument("--style", choices=sorted(STYLES))
    prepare_cli.add_argument("--tool", choices=sorted(HOST_TOOLS), default="image_gen__imagegen")
    receiver = commands.add_parser("receive")
    receiver.add_argument("--request", required=True)
    receiver.add_argument("--source-file", required=True)
    receiver.add_argument(
        "--backend",
        choices=("host-imagegen",),
        default="host-imagegen",
        help="Host image backend (Codex image_gen__imagegen, Gemini/Antigravity image-generator, or Claude host image tool)",
    )
    api = commands.add_parser("api")
    api.add_argument("--request", required=True)
    api.add_argument("--model", required=True)
    api.add_argument("--base-url", default=API_BASE_URL)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            result = prepare(args.workspace, operation=args.operation, prompt=args.prompt, output=args.output,
                             references=args.reference, transparent=args.transparent, size=args.size,
                             exact_size=args.exact_size, style=args.style, tool=args.tool)
        else:
            request = json.loads(read_bytes(Path(args.request), MAX_REQUEST_BYTES).decode("utf-8"))
            if args.command == "receive":
                result = receive(request, read_bytes(Path(args.source_file)), backend=args.backend)
            else:
                # A serialized CLI has no trusted host-only authorization object.
                result = execute_api(request, model=args.model, base_url=args.base_url)
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, struct.error, zlib.error) as exc:
        print(json.dumps({"status": "error", "detail": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result.get("status") == "unavailable" else 0


if __name__ == "__main__":
    raise SystemExit(main())
