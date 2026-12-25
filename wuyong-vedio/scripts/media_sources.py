"""Search public media providers and fetch an eligible, fresh result in-process."""
from collections import OrderedDict
from datetime import datetime, timezone
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import tempfile
import time
from urllib.parse import unquote_plus, urlencode, urljoin, urlsplit

from source_providers import KEYS, KINDS, PROVIDERS, TERMS, validate_license
from timeline import safe_path

API_HOSTS = {"openverse": "api.openverse.org", "wikimedia": "commons.wikimedia.org",
             "internet_archive": "archive.org", "nasa": "images-api.nasa.gov",
             "pexels": "api.pexels.com", "pixabay": "pixabay.com", "polyhaven": "api.polyhaven.com"}
ASSET_HOSTS = {
    "openverse": r"upload\.wikimedia\.org|(?:live|farm\d+)\.staticflickr\.com|images-assets\.nasa\.gov",
    "wikimedia": r"upload\.wikimedia\.org",
    "internet_archive": r"archive\.org|(?:ia|dn)\d+\.[a-z]{2}\.archive\.org",
    "nasa": r"images-assets\.nasa\.gov",
    "pexels": r"(?:images|videos)\.pexels\.com",
    "pixabay": r"(?:cdn\.|videos\.)?pixabay\.com",
    "polyhaven": r"dl\.polyhaven\.org",
}
EXTENSIONS = {"image": {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"},
              "video": {"video/mp4": ".mp4", "video/webm": ".webm"}}
LIMITS = {"json": 4 << 20, "image": 20 << 20, "video": 128 << 20, "polyhaven": 128 << 20}
MIMES = {**EXTENSIONS, "json": {"application/json", "text/json"},
         "polyhaven": {"model/gltf+json", "application/json", "application/gltf-buffer",
                       "application/x-binary", "binary/octet-stream", "application/octet-stream",
                       "image/jpeg", "image/png", "image/vnd.radiance", "application/x-hdr"}}
TUN_RANGE = ipaddress.ip_network("198.18.0.0/15")
# Supplement ipaddress on older Python releases with special-purpose and transition ranges.
SPECIAL = tuple(map(ipaddress.ip_network, ("192.0.0.0/24", "192.88.99.0/24", "64:ff9b::/96",
                                            "64:ff9b:1::/48", "3fff::/20")))
_CACHE = OrderedDict()
_BLOBS = OrderedDict()
_LAST = {}


class _Failure(ValueError):
    """Only constant reason codes may be surfaced. Never include URLs, headers or server bodies."""
    delay = 1


def _destination(url, source, kind):
    if (not isinstance(url, str) or not url.isascii() or len(url) > 4096 or re.search(r"[\x00-\x20\\\x7f]", url)):
        raise _Failure("invalid_url")
    parsed = urlsplit(url)
    host = parsed.hostname
    if not host or parsed.scheme != "https" or parsed.netloc.lower() != host or parsed.fragment:
        raise _Failure("invalid_url")
    if kind == "json":
        if host != API_HOSTS[source]:
            raise _Failure("api_host_denied")
    elif not re.fullmatch(ASSET_HOSTS[source], host):
        raise _Failure("asset_host_denied")
    return host, (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")


def _tun_enabled(allow_tun_fake_ip):
    return allow_tun_fake_ip is True or os.environ.get("WUYONG_MEDIA_ALLOW_TUN_FAKE_IP") == "1"


def _resolve(host, allow_tun_fake_ip=False):
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses:
        raise _Failure("dns_failed")
    fake = 0
    for family, _, _, _, endpoint in addresses:
        ip = ipaddress.ip_address(endpoint[0])
        if family != (socket.AF_INET if ip.version == 4 else socket.AF_INET6) or endpoint[1] != 443:
            raise _Failure("nonpublic_address")
        if ip in TUN_RANGE:
            fake += 1
            continue
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_link_local or ip.is_loopback
                or ip.is_unspecified or any(ip in prefix for prefix in SPECIAL)
                or (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip.is_site_local))):
            raise _Failure("nonpublic_address")
    if fake:
        allowed_host = host in API_HOSTS.values() or any(
            re.fullmatch(pattern, host, re.ASCII) for pattern in ASSET_HOSTS.values())
        if fake != len(addresses) or not allowed_host or not _tun_enabled(allow_tun_fake_ip):
            raise _Failure("tun_fake_ip_blocked")
    return min(addresses, key=lambda row: row[0] != socket.AF_INET)


class _Connection(http.client.HTTPSConnection):
    def __init__(self, *args, allow_tun_fake_ip=False, **kwargs):
        self.allow_tun_fake_ip = allow_tun_fake_ip
        super().__init__(*args, **kwargs)

    def connect(self):
        # Connect directly to the exact checked sockaddr, preserving hostname verification and SNI.
        family, socktype, protocol, _, endpoint = _resolve(self.host, self.allow_tun_fake_ip)
        with socket.socket(family, socktype, protocol) as raw:
            raw.settimeout(self.timeout)
            raw.connect(endpoint)
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def _read(response, kind):
    mime = response.getheader("Content-Type", "").split(";")[0].lower().strip()
    allowed = MIMES[kind]
    if mime not in allowed or response.getheader("Content-Encoding", "identity").lower() != "identity":
        raise _Failure("unsupported_mime")
    size = response.getheader("Content-Length")
    limit = LIMITS[kind]
    if size is not None and (not size.isdecimal() or len(size) > 12 or not 0 < int(size) <= limit):
        raise _Failure("invalid_size")
    data = response.read(limit + 1)
    if not data or len(data) > limit or (size is not None and len(data) != int(size)):
        raise _Failure("invalid_size")
    return mime, data


def _request(source, url, kind, secret=None, *, allow_tun_fake_ip=False):
    if secret and (kind != "json" or source not in KEYS):
        raise _Failure("credential_destination_denied")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    if not context.cert_store_stats()["x509_ca"] and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    for _ in range(4):
        host, path = _destination(url, source, kind)
        headers = {"User-Agent": "WuyongMedia/0.2.0 (https://github.com/dodomouse/mouse-skill)"}
        if secret:
            if source == "pexels":
                headers["Authorization"] = secret
            elif source == "pixabay":
                path += ("&" if "?" in path else "?") + urlencode({"key": secret})
        wait = _LAST.get(host, 0) + (3 if source == "openverse" and kind == "json" else 0.25) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _LAST[host] = time.monotonic()
        conn = _Connection(host, 443, timeout=12, context=context, allow_tun_fake_ip=allow_tun_fake_ip)
        try:
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if secret or source == "polyhaven" or not location:
                    raise _Failure("redirect_denied")
                url = urljoin(url, location)
                continue
            if response.status in (429, 502, 503, 504):
                failure = _Failure("rate_limited" if response.status == 429 else "busy")
                retry = response.getheader("Retry-After", "1")
                failure.delay = max(1, int(retry)) if retry.isdecimal() and len(retry) < 4 else 60
                raise failure
            if response.status != 200:
                raise _Failure("http_error")
            return _read(response, kind)
        except ssl.SSLCertVerificationError:
            raise _Failure("tls_verification_failed") from None
        except socket.gaierror:
            raise _Failure("dns_failed") from None
        except TimeoutError:
            raise _Failure("request_timeout") from None
        except (ConnectionResetError, BrokenPipeError, ssl.SSLEOFError, http.client.IncompleteRead):
            raise _Failure("connection_interrupted") from None
        except ssl.SSLError:
            raise _Failure("tls_error") from None
        except (OSError, http.client.HTTPException):
            raise _Failure("transport_error") from None
        finally:
            conn.close()
    raise _Failure("too_many_redirects")


def _cached_request(source, url, kind, secret=None, *, allow_tun_fake_ip=False):
    # In-memory only for data used to authorize reuse. Do not persist API responses or credentials.
    cache_key = (source, url, kind, _tun_enabled(allow_tun_fake_ip))
    cached = _CACHE.get(cache_key)
    if cached and cached[0] > time.monotonic():
        return cached[1]
    for attempt in range(2):
        try:
            mime, raw = _request(source, url, kind, secret, allow_tun_fake_ip=allow_tun_fake_ip)
            if kind != "json":
                return mime, raw
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise _Failure("invalid_payload")
            if secret and secret in unquote_plus(json.dumps(data, ensure_ascii=False)):
                raise _Failure("unsafe_payload")
            if "error" in data:
                if data["error"].get("code") in ("cirrussearch-too-busy-error", "maxlag", "ratelimited"):
                    raise _Failure("busy")
                raise _Failure("api_error")
            if len(_CACHE) >= 24:
                _CACHE.popitem(last=False)
            _CACHE[cache_key] = (time.monotonic() + (86400 if source == "pixabay" else 60), data)
            return data
        except _Failure as error:
            if attempt or error.delay > 5 or str(error) not in (
                    "busy", "rate_limited", "request_timeout", "connection_interrupted"):
                raise
            time.sleep(error.delay)


def _digest(record):
    return hashlib.sha256(json.dumps(record, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class _Candidate(dict):
    # Only a live result is accepted by download(). Deserialized records are for display, never authority.
    def __init__(self, values, *, from_disk=False):
        super().__init__(values)
        self.digest = _digest(values)
        self.expires = time.monotonic() + 300
        self.from_disk = from_disk


def check_page(source, page):
    sites = {"pexels": ("www.pexels.com", "pexels.com"), "pixabay": ("pixabay.com", "www.pixabay.com"),
             "nasa": ("images.nasa.gov",)}
    if source in sites and (page.netloc not in sites[source] or not page.path.strip("/")):
        raise ValueError("Unexpected provider source page")


def _candidate(source, kind, row, *, from_disk=False):
    if not row:
        return None
    try:
        _destination(row["url"], source, kind)
        page = urlsplit(row["source_url"])
        check_page(source, page)
        if (page.scheme != "https" or not page.hostname or page.username is not None
                or re.search(r"(?:\?|&)(?:api_?key|key|token|authorization|signature)=",
                             unquote_plus(row["url"] + " " + row["source_url"]), re.I)
                or any(not v or len(v) > 2048 or re.search(r"[\x00-\x1f\x7f]", v) for v in row.values())):
            return None
    except ValueError:
        return None
    validate_license(source, row["license"], row["license_url"], confirm_provider_terms=True)
    conditional = TERMS.get(source) == (row["license"], row["license_url"])
    item_id = source + "-" + _digest([kind, row["url"], row["source_url"]])[:24]
    return _Candidate(dict(row, source=source, id=item_id, kind=kind, downloadable=not conditional,
                           provider_terms_confirmation_required=conditional,
                           attribution=f"{row['title']} — {row['author']} ({row['license']})",
                           modifications="Original file, no edits at retrieval"), from_disk=from_disk)


def _pixabay_preview(cache_dir, url, fetch):
    # The service requires 24h request caching. Stored previews never confer download rights.
    if cache_dir is None:
        return fetch(), False
    root = safe_path(cache_dir)
    root.mkdir(parents=True, exist_ok=True)
    prefix = _digest(url)
    for path in root.glob(prefix + ".*.preview.json"):
        path = safe_path(path)
        if not path.is_file() or path.stat().st_size > LIMITS["json"]:
            raise _Failure("invalid_cache")
        if time.time() - path.stat().st_mtime < 86400:
            raw = path.read_bytes()
            if path.name.split(".")[1] != hashlib.sha256(raw).hexdigest():
                raise _Failure("invalid_cache")
            return json.loads(raw), True
    data = fetch()
    raw = json.dumps(data, ensure_ascii=False).encode()
    path = safe_path(root / f"{prefix}.{hashlib.sha256(raw).hexdigest()}.{time.time_ns()}.preview.json")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staged = Path(tmp) / "result"
        staged.write_bytes(raw)
        os.link(staged, safe_path(path))
    return data, False


def _search_one(source, kind, query, limit, cache_dir, allow_tun_fake_ip):
    secret = os.environ.get(KEYS[source]) if source in KEYS else None
    if source in KEYS and not secret:
        return [], {"status": "unavailable", "reason": "key_missing", "count": 0}
    if kind not in KINDS[source]:
        return [], {"status": "unavailable", "reason": "unsupported_kind", "count": 0}

    from_disk = False

    def api(endpoint, **params):
        nonlocal from_disk
        url = endpoint + ("?" + urlencode(params) if params else "")
        def fetch():
            return _cached_request(source, url, "json", secret, allow_tun_fake_ip=allow_tun_fake_ip)
        if source == "pixabay":
            data, from_disk = _pixabay_preview(cache_dir, url, fetch)
            return data
        return fetch()

    rows = []
    for row in PROVIDERS[source](api, query, kind, max(12, limit)):
        item = _candidate(source, kind, row, from_disk=from_disk)
        if (item and not (secret and secret in unquote_plus(json.dumps(item, ensure_ascii=False)))
                and all(existing["id"] != item["id"] for existing in rows)):
            rows.append(item)
        if len(rows) >= limit:
            break
    return rows, {"status": "ok", "count": len(rows)}


def search(query, kind, sources=None, limit=10, cache_dir=None, *, allow_tun_fake_ip=False):
    if (not isinstance(query, str) or not query.strip() or len(query) > 160 or kind not in EXTENSIONS
            or type(limit) is not int or not 1 <= limit <= 50):
        raise ValueError("Invalid media query, kind or limit")
    defaults = [name for name in PROVIDERS if name not in KEYS and kind in KINDS[name]]
    queue = list(dict.fromkeys(sources or defaults))
    if any(name not in PROVIDERS for name in queue):
        raise ValueError("Unknown media source")
    results, statuses = [], {}
    for name in queue:
        try:
            rows, status = _search_one(name, kind, query, limit, cache_dir, allow_tun_fake_ip)
            results.extend(rows)
        except _Failure as exc:
            status = {"status": "error", "reason": str(exc), "count": 0}
        except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, AttributeError,
                RecursionError, TypeError, OverflowError):
            status = {"status": "error", "reason": "transport_or_payload_error", "count": 0}
        statuses[name] = status
        if (name in KEYS and status["status"] != "ok") or status.get("reason") in ("busy", "rate_limited"):
            queue.extend(other for other in defaults if other not in queue)
    results.sort(key=lambda v: not v["downloadable"])
    return {"results": results[:limit], "sources": statuses}


def check_candidate(candidate, *, confirm_provider_terms=False):
    if (not isinstance(candidate, _Candidate) or candidate.digest != _digest(candidate)
            or time.monotonic() >= candidate.expires):
        raise ValueError("Re-run search to obtain an unchanged, fresh candidate")
    validate_license(candidate["source"], candidate["license"], candidate["license_url"],
                     confirm_provider_terms=confirm_provider_terms)


def _verify_preview(candidate, allow_tun_fake_ip):
    # The preview is mutable workspace data. Query by ID rather than duplicating the cached
    # search. Require the authenticated provider to return the identical asset and rights.
    item_id = candidate.get("provider_id")
    secret = os.environ.get(KEYS["pixabay"])
    if candidate["source"] != "pixabay" or not secret or not item_id:
        raise ValueError("Unverified preview")

    def lookup(endpoint, **params):
        return _cached_request("pixabay", endpoint + "?" + urlencode(params), "json", secret,
                               allow_tun_fake_ip=allow_tun_fake_ip)

    try:
        for row in PROVIDERS["pixabay"](lookup, "", candidate["kind"], 1, item_id=item_id):
            fresh = _candidate("pixabay", candidate["kind"], row)
            if fresh and fresh.digest == candidate.digest:
                return
    except _Failure:
        raise
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
            RecursionError, OverflowError, http.client.HTTPException):
        pass
    raise ValueError("Unverified preview")


def download(candidate, cache_dir, *, confirm_provider_terms=False, allow_tun_fake_ip=False):
    check_candidate(candidate, confirm_provider_terms=confirm_provider_terms)
    if candidate.from_disk:
        _verify_preview(candidate, allow_tun_fake_ip)
    source, kind = candidate["source"], candidate["kind"]
    root = safe_path(cache_dir)
    root.mkdir(parents=True, exist_ok=True)
    cache_key = (root, candidate.digest, _tun_enabled(allow_tun_fake_ip))
    cached = _BLOBS.get(cache_key)
    if cached and cached[0] > time.monotonic():
        _, filename, size, fetched = cached
        path = safe_path(root / filename)
    else:
        try:
            mime, data = _cached_request(source, candidate["url"], kind, allow_tun_fake_ip=allow_tun_fake_ip)
        except _Failure:
            raise
        except (OSError, ValueError, http.client.HTTPException):
            raise ValueError("Media download failed or was denied") from None
        size = len(data)
        fetched = datetime.now(timezone.utc).isoformat()
        path = safe_path(root / (hashlib.sha256(data).hexdigest() + EXTENSIONS[kind][mime]))
        if not path.exists():
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                staged = Path(tmp) / "asset"
                staged.write_bytes(data)
                os.link(staged, safe_path(path))
        if len(_BLOBS) >= 128:
            _BLOBS.popitem(last=False)
        _BLOBS[cache_key] = time.monotonic() + 300, path.name, size, fetched
    if not path.is_file() or path.stat().st_size != size:
        raise ValueError("Cache integrity check failed")
    with path.open("rb") as fp:
        if hashlib.file_digest(fp, "sha256").hexdigest() != path.stem:
            raise ValueError("Cache integrity check failed")
    metadata = {key: candidate[key] for key in ("source", "source_url", "author", "license",
                                               "license_url", "attribution", "modifications")}
    metadata["fetched_at"] = fetched
    if TERMS.get(source) == (metadata["license"], metadata["license_url"]):
        metadata["provider_terms_confirmed"] = True
    return path, metadata
