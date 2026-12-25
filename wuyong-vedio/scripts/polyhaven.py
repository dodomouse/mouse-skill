"""Optional Poly Haven CC0 library. Only sealed glTF and Radiance HDR reach Blender."""
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

import media_sources
import timeline

API = "https://api.polyhaven.com"
CDN = "https://dl.polyhaven.org/file/ph-assets"
TERMS = "https://github.com/Poly-Haven/Public-API/blob/master/ToS.md"
CREDIT = "Powered by Poly Haven"
TYPES = {"model": ("models", 2), "hdri": ("hdris", 0)}
LIMIT = 128 << 20
GENERIC = {"application/octet-stream", "binary/octet-stream", "application/x-binary"}
MIME = {".gltf": {"model/gltf+json", "application/json"}, ".bin": {"application/gltf-buffer"},
        ".jpg": {"image/jpeg"}, ".png": {"image/png"}, ".hdr": {"image/vnd.radiance", "application/x-hdr"}}


def add_commands(sub):
    for cmd in ("polyhaven-search", "polyhaven-fetch"):
        parser = sub.add_parser(cmd, help=CREDIT)
        parser.add_argument("kind", choices=TYPES)
        if cmd == "polyhaven-search":
            parser.add_argument("query")
            parser.add_argument("--limit", type=int, default=10)
        else:
            parser.add_argument("id")
            parser.add_argument("out_dir", type=Path)
            parser.add_argument("--resolution", choices=("1k", "2k"), default="1k")
        parser.add_argument("--allow-tun-fake-ip", action="store_true",
                            help="Permit supported local TUN fake IPs with verified TLS")


def _object(data):
    try:
        parsed = json.loads(data.decode("utf-8"), object_pairs_hook=timeline._unique)
    except (ValueError, RecursionError):
        raise ValueError("Malformed Poly Haven JSON") from None
    if not isinstance(parsed, dict):
        raise ValueError("Expected a Poly Haven JSON object")
    return parsed


def _api(path, args):
    _, data = media_sources._request("polyhaven", API + path, "json",
                                     allow_tun_fake_ip=args.allow_tun_fake_ip)
    return _object(data)


def _record(key, row, kind):
    if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", key):
        raise ValueError("Invalid Poly Haven id")
    if (not isinstance(row, dict) or type(row.get("type")) is not int or row["type"] != TYPES[kind][1]
            or not isinstance(row.get("authors"), dict) or not 1 <= len(row["authors"]) <= 32):
        raise ValueError("Missing or mismatched Poly Haven metadata")
    for value in (row.get("name"), *row["authors"]):
        if not isinstance(value, str) or not value.strip() or not value.isprintable() or len(value) > 200:
            raise ValueError("Invalid Poly Haven credit")
    return dict(id=key, kind=kind, title=row["name"], author=", ".join(row["authors"]),
                source="Poly Haven", source_url="https://polyhaven.com/a/" + key,
                license="CC0-1.0", license_url="https://polyhaven.com/license")


def _search(args):
    words = args.query.replace("_", " ").casefold().split()
    if not words or len(args.query) > 128 or not 1 <= args.limit <= 50:
        raise ValueError("Expected a search term and a limit of 1–50")
    # Do not disclose the user's query. Search the public type list locally.
    records = _api("/assets?t=" + TYPES[args.kind][0], args)
    results = []
    for key, row in records.items():
        try:
            item = _record(key, row, args.kind)
        except ValueError:
            continue
        terms = [key.replace("_", " "), item["title"]]
        for field in ("categories", "tags"):
            if isinstance(row.get(field), list):
                terms.extend(tag for tag in row[field] if isinstance(tag, str))
        text = " ".join(terms).casefold()
        if all(word in text for word in words):
            results.append(item)
            if len(results) == args.limit:
                break
    return dict(status="ok", credit=CREDIT, terms=TERMS, results=results)


def _manifest(args):
    model = args.kind == "model"
    family, ext = ("gltf", "gltf") if model else ("hdri", "hdr")
    version = args.resolution
    try:
        main = _api("/files/" + args.id, args)[family][version][ext]
        parts = main.get("include", {})
    except (KeyError, TypeError, AttributeError):
        raise ValueError("Requested safe Poly Haven variant unavailable") from None
    if not isinstance(parts, dict) or len(parts) > 33 or (not model and parts):
        raise ValueError("Unsupported asset dependencies")
    key = re.escape(args.id)
    name = f"{args.id}_{version}.{ext}"
    root = f"Models/gltf/{version}/{args.id}" if model else f"HDRIs/hdr/{version}"
    total = 0
    for path, meta in [(name, main), *parts.items()]:
        if (not isinstance(meta, dict) or type(meta.get("size")) is not int or meta["size"] <= 0
                or not isinstance(meta.get("md5"), str) or not re.fullmatch("[0-9a-f]{32}", meta["md5"])
                or not isinstance(meta.get("url"), str)):
            raise ValueError("Missing Poly Haven size or checksum")
        if meta is main:
            valid = meta["url"] == f"{CDN}/{root}/{name}"
        elif path == args.id + ".bin":
            valid = re.fullmatch(re.escape(CDN) + rf"/Models/gltf/(?:1|2|4|8|16)k/{key}/{key}\.bin", meta["url"])
        elif re.fullmatch(r"textures/[a-zA-Z0-9_-]{1,180}\.(jpg|png)", path):
            file = Path(path)
            valid = meta["url"] == f"{CDN}/Models/{file.suffix[1:]}/{version}/{args.id}/{file.name}"
        else:
            valid = False
        if not valid:
            raise ValueError("Invalid model dependency or CDN path")
        total += meta["size"]
    if total > LIMIT or (model and main["size"] > 8 << 20):
        raise ValueError("Poly Haven asset exceeds byte budget")
    return name, main, parts


def _download(name, meta, args, receipts):
    mime, data = media_sources._request("polyhaven", meta["url"], "polyhaven",
                                        allow_tun_fake_ip=args.allow_tun_fake_ip)
    if mime not in GENERIC | MIME[Path(name).suffix] or len(data) != meta["size"]:
        raise ValueError("Unexpected Poly Haven media type or byte count")
    # The API supplies MD5 for transport corruption. Record a separate SHA-256.
    if hashlib.md5(data, usedforsecurity=False).hexdigest() != meta["md5"]:
        raise ValueError("Poly Haven checksum mismatch")
    receipts.append(dict(file=name, url=meta["url"], bytes=len(data), md5=meta["md5"],
                         sha256=hashlib.sha256(data).hexdigest()))
    return data


def _seal(data, parts, args, receipts):
    doc = _object(data)
    if not isinstance(doc.get("asset"), dict) or doc["asset"].get("version") != "2.0":
        raise ValueError("Expected glTF 2.0")
    for name, limit in (("nodes", 2048), ("meshes", 512), ("textures", 64), ("images", 32), ("buffers", 1)):
        rows = doc.get(name, [])
        if not isinstance(rows, list) or len(rows) > limit:
            raise ValueError("Unsupported Poly Haven model complexity")
    refs = {}
    for group in ("buffers", "images"):
        for row in doc.get(group, []):
            uri = row.get("uri") if isinstance(row, dict) else None
            if not isinstance(uri, str) or uri not in parts or uri in refs:
                raise ValueError("Undeclared or duplicate glTF dependency")
            if group == "buffers":
                if not uri.endswith(".bin") or row.get("byteLength") != parts[uri]["size"]:
                    raise ValueError("Invalid Poly Haven buffer")
                mime = "application/octet-stream"
            else:
                mime = {".jpg": "image/jpeg", ".png": "image/png"}.get(Path(uri).suffix)
                if not mime or row.get("mimeType", mime) != mime:
                    raise ValueError("Invalid Poly Haven image")
            refs[uri] = row, mime
    if not doc.get("buffers") or refs.keys() != parts.keys():
        raise ValueError("Manifest and glTF dependencies differ")
    # Only use checked, same-asset CDN URLs. Never dereference a URI from glTF.
    for uri, (row, mime) in refs.items():
        body = _download(uri, parts[uri], args, receipts)
        if ((mime == "image/jpeg" and not (body.startswith(b"\xff\xd8\xff") and body.endswith(b"\xff\xd9")))
                or (mime == "image/png" and not (body.startswith(b"\x89PNG\r\n\x1a\n")
                                                 and body.endswith(b"IEND\xaeB\x60\x82")))):
            raise ValueError("Invalid texture signature or truncated texture")
        row["uri"] = f"data:{mime};base64," + base64.b64encode(body).decode("ascii")
    return json.dumps(doc, allow_nan=False, separators=(",", ":")).encode("utf-8")


def execute(args):
    if args.action == "polyhaven-search":
        return _search(args)
    import model_guard

    out = timeline.safe_path(args.out_dir)
    if out.exists():
        raise FileExistsError("Select a new Poly Haven output directory")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", args.id):
        raise ValueError("Invalid Poly Haven id")
    record = _record(args.id, _api("/info/" + args.id, args), args.kind)
    name, main, parts = _manifest(args)
    receipts = []
    data = _download(name, main, args, receipts)
    model = args.kind == "model"
    if model:
        data = _seal(data, parts, args, receipts)
    filename = f"{args.id}.gltf" if model else f"{args.id}.hdr"
    path = timeline.safe_path(out / filename).relative_to(Path.cwd()).as_posix()
    record.update(path=path, resolution=args.resolution, bytes=len(data), downloads=receipts,
                  fetched_at=datetime.now(timezone.utc).isoformat(), sha256=hashlib.sha256(data).hexdigest(),
                  modifications="Embedded geometry and textures" if model else "Original Radiance HDR")
    ledger = dict(schema_version=1, credit=CREDIT, terms=TERMS, items=[record])
    credits = (f"# {CREDIT}\n\n{record['source_url']}\n\n    Author: {record['author']}\n"
               f"    License: CC0-1.0 ({record['license_url']})\n    SHA-256: {record['sha256']}\n"
               f"\nAPI terms: {TERMS}\n\n" +
               "".join(f"    {d['file']}  {d['sha256']}\n" for d in receipts))
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        staged = Path(tmp) / filename
        with staged.open("xb") as fp:
            fp.write(data)
        (model_guard.validate_model if model else model_guard.validate_hdri)(staged)
        timeline.safe_path(out).mkdir()
        os.link(staged, out / filename)
        timeline._write(out / "assets.json", ledger)
        with timeline.safe_path(out / "credits.md").open("x", encoding="utf-8") as fp:
            fp.write(credits)
    return dict(status="ok", credit=CREDIT, path=path, sha256=record["sha256"],
                assets=str(out / "assets.json"), credits=str(out / "credits.md"))
