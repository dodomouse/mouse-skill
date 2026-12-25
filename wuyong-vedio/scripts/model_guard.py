"""Bounded, self-contained glTF 2 and Radiance inputs for the optional renderer."""
import base64
import json
import math
import re
import struct

import timeline


def _read(path, extensions, limit):
    path = timeline.safe_path(path)
    if (path.suffix.lower() not in extensions or not path.is_file()
            or not 0 < path.stat().st_size <= limit):
        raise ValueError("Invalid asset path, extension or size")
    return path.read_bytes()


def _tree(value, depth=0):
    if depth > 48:
        raise ValueError("Model nesting too deep")
    if isinstance(value, dict):
        for key, child in value.items():
            if key.casefold() in ("script", "python", "filepath", "url", "file"):
                raise ValueError("External assets and scripts are disabled")
            if key.casefold() == "uri" and (key != "uri" or not isinstance(child, str)
                                             or not child.startswith("data:")):
                raise ValueError("Only embedded glTF resources are allowed")
            _tree(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            _tree(child, depth + 1)
    elif type(value) is float and not math.isfinite(value):
        raise ValueError("Nonfinite glTF number")


def _embedded(uri, types):
    prefix, sep, payload = uri.partition(",")
    if not sep or prefix not in {"data:" + t + ";base64" for t in types}:
        raise ValueError("Unsupported embedded resource")
    return base64.b64decode(payload, validate=True)


def _parse_glb(raw):
    magic, version, length, size, tag = struct.unpack_from("<4sIII4s", raw)
    end = 20 + size
    if (magic != b"glTF" or version != 2 or length != len(raw)
            or tag != b"JSON" or end > length or end % 4):
        raise ValueError("Invalid GLB header")
    if end == length:
        return raw[20:end], None
    n, kind = struct.unpack_from("<I4s", raw, end)
    if kind != b"BIN\x00" or n % 4 or end + 8 + n != length:
        raise ValueError("Invalid GLB binary chunk")
    return raw[20:end], raw[end+8:]


def _uint(value, limit):
    if type(value) is not int or not 0 <= value <= limit:
        raise ValueError("Invalid glTF count or index")
    return value


def _texture_pixels(blob):
    """Bound decoded dimensions before handing an embedded texture to Blender."""
    if len(blob) > 32 << 20:
        raise ValueError("Oversized texture")
    if bytes(blob[:8]) == b"\x89PNG\r\n\x1a\n" and bytes(blob[12:16]) == b"IHDR":
        w, h = struct.unpack_from(">II", blob, 16)
    elif bytes(blob[:2]) == b"\xff\xd8" and bytes(blob[-2:]) == b"\xff\xd9":
        pos = 2
        while pos + 9 <= len(blob) and blob[pos] == 255:
            marker, size = struct.unpack_from(">BH", blob, pos+1)
            if size < 2 or pos + 2 + size > len(blob) or marker == 0xda:
                raise ValueError("Invalid JPEG header")
            if marker in (0xc0, 0xc1, 0xc2) and size >= 8:
                h, w = struct.unpack_from(">HH", blob, pos+5)
                break
            pos += size + 2
        else:
            raise ValueError("Missing JPEG dimensions")
    else:
        raise ValueError("Unsupported texture")
    if not 0 < w <= 8192 or not 0 < h <= 8192:
        raise ValueError("Invalid texture size")
    return w*h


def _model(data, binary):
    _tree(data)
    if data["asset"]["version"] != "2.0" or not data["meshes"] or not data["nodes"]:
        raise ValueError("Expected a glTF 2 mesh")
    for key, limit in (("nodes", 4096), ("meshes", 512), ("images", 64), ("buffers", 64),
                       ("accessors", 8192), ("bufferViews", 8192), ("materials", 256)):
        rows = data.get(key, [])
        if not isinstance(rows, list) or len(rows) > limit or any(not isinstance(x, dict) for x in rows):
            raise ValueError("Unsupported glTF complexity")
    if data.get("extensionsRequired") or data.get("animations") or data.get("skins"):
        raise ValueError("Use an uncompressed static glTF mesh")
    buffers = []
    for i, row in enumerate(data["buffers"]):
        content = (binary if not i and "uri" not in row else
                   _embedded(row["uri"], ("application/octet-stream", "application/gltf-buffer")))
        size = _uint(row["byteLength"], 128 << 20)
        if not size or not content or not size <= len(content) <= size + 3:
            raise ValueError("Inconsistent buffer length")
        buffers.append(memoryview(content)[:size])
    views = []
    for view in data["bufferViews"]:
        buf = buffers[_uint(view["buffer"], len(buffers)-1)]
        start = _uint(view.get("byteOffset", 0), len(buf))
        count = _uint(view["byteLength"], len(buf)-start)
        views.append(buf[start:start+count])
    if not views or sum(_uint(a["count"], 6_000_000) for a in data["accessors"]) > 12_000_000:
        raise ValueError("Invalid mesh buffer budget")
    for acc in data["accessors"]:
        index = _uint(acc["bufferView"], len(views)-1)
        components = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
        size = components * {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}[acc["componentType"]]
        stride = _uint(data["bufferViews"][index].get("byteStride", size), 252)
        start = _uint(acc.get("byteOffset", 0), len(views[index]))
        if ("sparse" in acc or not acc["count"] or stride < size or
                start + stride*(acc["count"] - 1) + size > len(views[index])):
            raise ValueError("Invalid glTF accessor range")
    pixels = 0
    for image in data.get("images", []):
        if "uri" in image:
            blob = _embedded(image["uri"], ("image/png", "image/jpeg"))
        else:
            blob = views[_uint(image["bufferView"], len(views)-1)]
        pixels += _texture_pixels(blob)
        if pixels > 64_000_000:
            raise ValueError("Combined texture budget exceeded")
    nodes = data["nodes"]
    parents = {}
    for i, node in enumerate(nodes):
        if "mesh" in node:
            _uint(node["mesh"], len(data["meshes"])-1)
        for child in node.get("children", []):
            if _uint(child, len(nodes)-1) in parents:
                raise ValueError("Duplicate glTF parent")
            parents[child] = i
    for i in parents:
        for _ in range(128):
            if i not in parents:
                break
            i = parents[i]
        else:
            raise ValueError("Cyclic or excessively deep glTF graph")
    if not any("mesh" in n for n in nodes):
        raise ValueError("No mesh node")
    for mesh in data["meshes"]:
        if not mesh["primitives"]:
            raise ValueError("Missing primitives")
        for primitive in mesh["primitives"]:
            idx = _uint(primitive["attributes"]["POSITION"], len(data["accessors"])-1)
            acc = data["accessors"][idx]
            if acc["type"] != "VEC3" or not acc["count"] or not views[_uint(acc["bufferView"], len(views)-1)]:
                raise ValueError("Missing mesh positions")


def validate_model(path):
    raw = _read(path, {".glb", ".gltf"}, 192 << 20)
    try:
        text, binary = _parse_glb(raw) if str(path).lower().endswith(".glb") else (raw, None)
        _model(json.loads(text.decode("utf-8"), object_pairs_hook=timeline._unique), binary)
    except (IndexError, KeyError, TypeError, AttributeError, RecursionError, struct.error) as exc:
        raise ValueError("Malformed glTF document") from exc


def validate_hdri(path):
    raw = _read(path, {".hdr"}, 128 << 20)
    header, sep, body = raw.partition(b"\n\n")
    if (not sep or len(header) > 8192 or header.splitlines()[0:1] not in ([b"#?RADIANCE"], [b"#?RGBE"])
            or b"FORMAT=32-bit_rle_rgbe" not in header.splitlines()):
        raise ValueError("Invalid Radiance HDR header")
    match = re.match(rb"-Y ([1-9]\d{0,4}) \+X ([1-9]\d{0,4})\n", body)
    if not match:
        raise ValueError("Invalid HDR resolution")
    h, w = map(int, match.groups())
    if not (8 <= w <= 8192 and h <= 4096):
        raise ValueError("HDR dimensions out of range")
    pos = match.end()
    for _ in range(h):
        if body[pos:pos+4] != struct.pack(">BBH", 2, 2, w):
            raise ValueError("Invalid RGBE scanline")
        pos += 4
        for _ in range(4):
            left = w
            while left > 0:
                if pos >= len(body) or not body[pos]:
                    raise ValueError("Invalid HDR packet")
                code = body[pos]
                left -= code - 128 if code > 128 else code
                pos += 2 if code > 128 else 1 + code
            if left:
                raise ValueError("HDR scanline length mismatch")
    if pos != len(body):
        raise ValueError("HDR payload length mismatch")
