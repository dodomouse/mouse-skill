"""Normalize provider-specific public records. Only explicit, supported grants survive."""
import html
import re
from urllib.parse import quote

KINDS = {"openverse": ("image",), "wikimedia": ("image", "video"), "internet_archive": ("video",),
         "nasa": ("image", "video"), "pexels": ("image", "video"), "pixabay": ("image", "video")}
KEYS = {"pexels": "PEXELS_API_KEY", "pixabay": "PIXABAY_API_KEY"}
TERMS = {
    "nasa": ("NASA Media Guidelines", "https://www.nasa.gov/nasa-brand-center/images-and-media/"),
    "pexels": ("Pexels License", "https://www.pexels.com/license/"),
    "pixabay": ("Pixabay Content License", "https://pixabay.com/service/license-summary/"),
}
CC = {"CC0-1.0": "publicdomain/zero/1.0", "PDM-1.0": "publicdomain/mark/1.0",
      **{f"CC-BY-{v}": f"licenses/by/{v}" for v in ("1.0", "2.0", "2.5", "3.0", "4.0")}}
CC_URLS = {code: f"https://creativecommons.org/{path}/" for code, path in CC.items()}


def validate_license(source, license, license_url, *, confirm_provider_terms=False):
    if not all(isinstance(v, str) for v in (source, license, license_url)) or source not in KINDS:
        raise ValueError("Invalid source or license")
    if TERMS.get(source) == (license, license_url):
        if confirm_provider_terms is not True:
            raise ValueError("provider_terms_confirmation_required")
        return
    if source == "nasa" and (license, license_url) == ("Public Domain", TERMS["nasa"][1]):
        return
    if source in TERMS:
        raise ValueError("Source terms do not establish public reuse rights")
    if CC_URLS.get(license) == license_url:
        return
    raise ValueError("Missing, restricted or inconsistent license")


def _cc(url):
    if not isinstance(url, str):
        return None
    canonical = re.sub(r"^http://", "https://", url.strip()).rstrip("/") + "/"
    return next(((code, link) for code, link in CC_URLS.items() if link == canonical), None)


def _text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(re.sub(r"<[^>]*>", " ", html.unescape(value)).split())


def _item(title, url, page, author, grant):
    if not grant or not all(isinstance(v, str) and v.strip() for v in (url, page, author)):
        return None
    author = _text(author)
    if not author or author.lower() in ("unknown", "anonymous", "n/a", "unknown author"):
        return None
    return {"title": _text(title)[:256] or "Untitled", "url": url, "source_url": page,
            "author": author, "license": grant[0], "license_url": grant[1]}


def openverse(api, q, kind, n):
    data = api("https://api.openverse.org/v1/images/", q=q, page_size=min(n, 10), license="by,cc0,pdm")
    for row in data["results"]:
        grant = _cc(row.get("license_url"))
        if not grant or row.get("mature") or row.get("license") not in ("cc0", "pdm", "by"):
            continue
        prefix = {"by": "CC-BY-", "cc0": "CC0-", "pdm": "PDM-"}[row["license"]]
        if not grant[0].startswith(prefix) or row.get("license_version") not in (None, grant[0].split("-")[-1]):
            continue
        yield _item(row.get("title"), row["url"], row["foreign_landing_url"], row.get("creator"), grant)


def wikimedia(api, q, kind, n):
    filetype = "bitmap" if kind == "image" else "video"
    data = api("https://commons.wikimedia.org/w/api.php", action="query", generator="search",
               gsrsearch=f"{q} filetype:{filetype}", gsrnamespace=6, gsrlimit=n, prop="imageinfo",
               iiprop="url|mime|extmetadata", iiextmetadatalanguage="en", format="json")
    for page in data.get("query", {}).get("pages", {}).values():
        for image in page.get("imageinfo", []):
            if not image.get("mime", "").startswith(kind + "/"):
                continue
            fields = {k: _text(v.get("value")) for k, v in image["extmetadata"].items()}
            code = fields.get("LicenseShortName", "").lower()
            grant = _cc(fields.get("LicenseUrl"))
            if code == "public domain" and not fields.get("LicenseUrl"):
                grant = ("PDM-1.0", CC_URLS["PDM-1.0"])
            if not grant or fields.get("Restrictions"):
                continue
            expected = {"CC0-1.0": {"cc0", "cc0 1.0"}, "PDM-1.0": {"public domain", "pdm 1.0"}}
            if code and code not in expected.get(grant[0], {grant[0].replace("-", " ").lower()}):
                continue
            yield _item(page["title"], image["url"], image.get("descriptionurl"),
                        fields.get("Attribution") or fields.get("Artist"), grant)


def internet_archive(api, q, kind, n):
    # Metadata is per item, not per search hit. Bound fan-out and prefer a small MP4 derivative.
    phrase = re.sub(r'["\\]', " ", q)
    data = api("https://archive.org/advancedsearch.php", q=f'mediatype:movies AND "{phrase}" AND licenseurl:*',
               rows=min(n, 6), output="json", **{"fl[]": "identifier"})
    for hit in data["response"]["docs"][:6]:
        key = hit.get("identifier", "")
        if not re.fullmatch(r"[a-zA-Z0-9_][\w.-]{0,160}", key):
            continue
        data = api("https://archive.org/metadata/" + key)
        meta = data["metadata"]
        grant = _cc(meta.get("licenseurl"))
        if (not grant or meta.get("access-restricted-item") or meta.get("identifier") != key
                or re.search(r"all rights reserved|non.?commercial|no.?deriv", str(meta.get("rights", "")), re.I)):
            continue
        files = [f for f in data["files"] if not f.get("private") and
                 re.fullmatch(r"[^/\\]+\.mp4", f.get("name", ""), re.I)]
        if files:
            file = min(files, key=lambda f: int(f.get("size") or 0))
            yield _item(meta.get("title"), f"https://archive.org/download/{key}/" + quote(file["name"]),
                        "https://archive.org/details/" + key, meta.get("creator"), grant)


def nasa(api, q, kind, n):
    data = api("https://images-api.nasa.gov/search", q=q, media_type=kind, page_size=n)
    manifests = 0
    for item in data["collection"]["items"]:
        info = item["data"][0]
        key = info["nasa_id"]
        credits = [_text(info[k]) for k in ("secondary_creator", "photographer", "credit") if info.get(k)]
        # The library also hosts third-party material. Do not infer rights from the host or center.
        if (not credits or any(not re.fullmatch(r"NASA(?:\s*/\s*(?:JSC|KSC|GSFC|HQ|MSFC|ARC))?", c, re.I)
                               for c in credits) or info.get("media_type") != kind
                or re.search(r"©|copyright|courtesy|third.party|all rights reserved|trademark|logo|insignia",
                             " ".join(str(v) for v in info.values()), re.I)):
            continue
        # "Public domain music" is not a grant for the video. Require an unambiguous
        # whole-item declaration and reject conflicting terms, even in another field.
        notices = [_text(info[k]) for k in ("rights", "license") if info.get(k)]
        if not notices:
            notices = [_text(info.get("description"))]
        public = all(re.fullmatch(r"(?:this (?:image|video) is in the )?public domain\.?", s, re.I)
                     for s in notices)
        people = re.search(r"\b(astronauts?|portraits?|people|persons?|faces?|crew|man|woman|staff)\b",
                           str(info), re.I)
        grant = ("Public Domain", TERMS["nasa"][1]) if public and not people else TERMS["nasa"]
        if not key or "/" in key or ".." in key:
            continue
        key = quote(key, safe="")
        if kind == "image":
            urls = [v["href"] for v in item.get("links", []) if v.get("render") == "image"]
        else:
            if manifests >= 4:
                break
            manifests += 1
            assets = api("https://images-api.nasa.gov/asset/" + key)
            urls = [v["href"] for v in assets["collection"]["items"] if v["href"].lower().endswith(".mp4")]
            urls.sort(key=lambda u: not u.endswith("~medium.mp4"))
        if urls:
            url = urls[0].replace(" ", "%20").replace("http://images-assets.nasa.gov/", "https://images-assets.nasa.gov/")
            yield _item(info["title"], url, "https://images.nasa.gov/details/" + key, credits[0], grant)


def pexels(api, q, kind, n):
    video = kind == "video"
    path = "videos" if video else "v1"
    data = api(f"https://api.pexels.com/{path}/search", query=q, per_page=n)
    for row in data["videos" if video else "photos"]:
        if video:
            files = [v for v in row["video_files"] if v.get("file_type") == "video/mp4" and v.get("width")]
            if files:
                url = min(files, key=lambda v: abs(v["width"] - 1280))["link"]
                yield _item(q, url, row["url"], row["user"]["name"], TERMS["pexels"])
        else:
            yield _item(row.get("alt"), row["src"]["large2x"], row["url"], row["photographer"], TERMS["pexels"])


def pixabay(api, q, kind, n, *, item_id=None):
    path = "videos/" if kind == "video" else ""
    params = {"id": item_id} if item_id else {"q": q, "per_page": max(3, n)}
    data = api("https://pixabay.com/api/" + path, **params, safesearch="true")
    for row in data["hits"]:
        url = row["videos"]["medium"]["url"] if path else row["largeImageURL"]
        item = _item(row.get("tags"), url, row["pageURL"], row.get("user"), TERMS["pixabay"])
        if item and re.fullmatch(r"[1-9][0-9]{0,18}", str(row.get("id"))):
            item["provider_id"] = str(row["id"])
        yield item


PROVIDERS = {"openverse": openverse, "wikimedia": wikimedia, "internet_archive": internet_archive,
             "nasa": nasa, "pexels": pexels, "pixabay": pixabay}
