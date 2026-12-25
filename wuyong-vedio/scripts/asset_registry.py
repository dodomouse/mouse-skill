"""Import verified media into new workspace ledgers without overwriting prior evidence."""
from datetime import datetime, timezone
import html
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

import timeline


def _relative(path):
    return timeline.safe_path(path).relative_to(Path.cwd()).as_posix()


def _decode(path, kind):
    image = kind == "image"
    formats = "png_pipe,jpeg_pipe,webp_pipe" if image else {
        ".mp4": "mov", ".webm": "matroska"
    }.get(path.suffix.lower())
    if not formats:
        raise ValueError("Unsupported media container")
    try:
        stream = timeline._probe(path, formats, "-select_streams", "v:0", "-show_entries",
                                 "stream=width,height,codec_name")["streams"][0]
        canvas = timeline._canvas(stream)
        codec = stream["codec_name"]
        if image:
            expected = {".png": "png", ".jpg": "mjpeg", ".jpeg": "mjpeg", ".webp": "webp"}
            if expected.get(path.suffix.lower()) != codec:
                raise ValueError("Image extension does not match decoded format")
            duration = 0
        else:
            duration = timeline._video(path, timeline.sha256(path))[0]["duration_us"]
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-abort_on", "empty_output",
                        "-protocol_whitelist",
                        "file", "-format_whitelist", formats, "-i", path, "-map", "0:v:0",
                        "-frames:v", "1" if image else str(timeline.MAX_FRAMES), "-f", "null", "-"],
                       timeout=180, check=True, stderr=subprocess.DEVNULL)
    except (KeyError, IndexError, StopIteration, TypeError, ZeroDivisionError,
            subprocess.SubprocessError) as exc:
        raise ValueError("Media failed decoding or metadata checks") from exc
    return dict(canvas, codec=codec, duration_us=duration)


def _host(receipt):
    path = timeline.safe_path(receipt)
    if not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Missing or oversized image receipt")
    doc = json.loads(path.read_text("utf-8"), object_pairs_hook=timeline._unique)
    if (not isinstance(doc, dict) or doc.get("schema_version") != "wuyong-image-receipt/v1"
            or doc.get("status") != "artifact_verified" or doc.get("backend") != "host-imagegen"
            or doc.get("operation") not in ("generate", "edit")
            or not re.fullmatch("[a-f0-9]{64}", str(doc.get("request_sha256", "")))
            or not isinstance(doc.get("output"), str)
            or any(type(doc.get(key)) is not int for key in ("width", "height", "bytes"))):
        raise ValueError("Expected verified wuyong-image host receipt")
    target = timeline.safe_path(doc["output"])
    digest = timeline.sha256(target)
    if digest != doc.get("sha256") or target.stat().st_size != doc["bytes"]:
        raise ValueError("Image does not match receipt")
    probe = _decode(target, "image")
    if (any(probe[k] != doc[k] for k in ("width", "height"))
            or {"png": "PNG", "mjpeg": "JPEG", "webp": "WEBP"}[probe["codec"]] != doc.get("format")):
        raise ValueError("Wrong image dimensions or format")
    evidence = _relative(path)
    return dict(path=_relative(target), sha256=digest, probe=probe, kind="image",
                source="host-imagegen", source_url=evidence, author="host-imagegen",
                license="user-confirmed", license_url=evidence, attribution="Host image generation",
                modifications=doc["operation"])


def validate_record(item):
    from source_providers import TERMS

    required = ("source_url", "author", "license", "license_url", "attribution",
                "modifications", "fetched_at")
    if any(not isinstance(item.get(k), str) or not item[k].strip() or
           any(ord(c) < 32 for c in item[k]) for k in required) or "probe" not in item:
        raise ValueError("Missing rights evidence")
    if datetime.fromisoformat(item["fetched_at"]).tzinfo is None:
        raise ValueError("Missing timezone")
    expected = TERMS.get(item["source"]) == (item["license"], item["license_url"])
    if "provider_terms_confirmed" in item and (item["provider_terms_confirmed"] is not True or not expected):
        raise ValueError("Unexpected provider terms confirmation")
    if item["source"] == "host-imagegen":
        record = _host(timeline._local(item["source_url"]))
        if any(item.get(k) != value for k, value in record.items()):
            raise ValueError("Inconsistent host receipt")
    else:
        import media_sources
        media_sources.validate_license(item["source"], item["license"], item["license_url"],
                                       confirm_provider_terms=item.get("provider_terms_confirmed", False))
        path = timeline._local(item["path"])
        if (path.parent != timeline.safe_path(".media-cache") or path.stem != item["sha256"]
                or path.suffix not in media_sources.EXTENSIONS[item["kind"]].values()):
            raise ValueError("Unexpected downloaded asset location or format")
        url = urlsplit(item["source_url"])
        if url.scheme != "https" or not url.hostname or url.username is not None:
            raise ValueError("Missing HTTPS source page")
        media_sources.check_page(item["source"], url)


def _credits(items):
    lines = ["# 素材署名", ""]
    for row in items:
        lines.append("## " + row["id"])
        for key in ("attribution", "author", "source", "source_url", "license", "license_url",
                    "provider_terms_confirmed", "modifications", "fetched_at", "sha256"):
            if key in row:
                # Treat every field as literal text, never as Markdown or HTML.
                value = row[key] if isinstance(row[key], str) else json.dumps(row[key])
                lines.extend(["", "    " + key + "  " + html.escape(" ".join(value.splitlines()))])
        lines.append("")
    return "\n".join(lines)


def execute(args):
    if args.action != "register-image":
        import media_sources
        tun = getattr(args, "allow_tun_fake_ip", False)
        confirmed = getattr(args, "confirm_provider_terms", False)
        found = media_sources.search(args.query, args.kind, args.sources, args.limit,
                                     cache_dir=timeline.safe_path(".media-cache"), allow_tun_fake_ip=tun)
        if args.action == "search-assets":
            return found
        matches = timeline._by_id(found["results"])
        if not matches and any(r.get("reason") == "tun_fake_ip_blocked" for r in found["sources"].values()):
            raise ValueError("tun_fake_ip_blocked")
        if len(set(args.id)) != len(args.id) or not set(args.id) <= matches.keys():
            raise ValueError("Choose unique IDs from the current search")
        for key in args.id:
            media_sources.check_candidate(matches[key], confirm_provider_terms=confirmed)
    out = timeline.safe_path(args.out_dir)
    if out.exists():
        raise ValueError("Choose a fresh output directory")
    items = []
    if args.base_assets:
        base, _ = timeline._load(args.base_assets)
        timeline._check("assets", base)
        items = base["items"]
        for row in items:
            if timeline.sha256(timeline._local(row["path"])) != row["sha256"]:
                raise ValueError("Base media changed")
            timeline._check_rights(row)
    if args.action == "register-image":
        if not args.rights_confirmed:
            raise ValueError("Host receipt alone does not establish usage rights")
        rows = [dict(_host(args.receipt), id=args.id, fetched_at=datetime.now(timezone.utc).isoformat())]
    else:
        rows = []
        for key in args.id:
            file, evidence = media_sources.download(matches[key], timeline.safe_path(".media-cache"),
                                                     confirm_provider_terms=confirmed, allow_tun_fake_ip=tun)
            path = timeline.safe_path(file)
            if not path.is_relative_to(timeline.safe_path(".media-cache")):
                raise ValueError("Invalid asset cache path")
            rows.append(dict(evidence, id=key, path=_relative(path), kind=args.kind,
                             sha256=timeline.sha256(path), probe=_decode(path, args.kind)))
    for item in rows:
        validate_record(item)
        item["rights_status"] = "verified"
    items.extend(rows)
    doc = dict(schema_version=1, items=items)
    timeline._by_id(items)
    timeline._check("assets", doc)
    out.mkdir(parents=True, exist_ok=False)
    timeline._write(out / "credits.json", doc)
    with timeline.safe_path(out / "credits.md").open("x", encoding="utf-8") as fp:
        fp.write(_credits(items))
    timeline._write(out / "assets.json", doc)
    return dict(status="ok", assets=_relative(out / "assets.json"), count=len(items))
