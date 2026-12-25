"""Offline provider, transport and evidence checks. No live account or media required."""
import json
import os
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import media_sources as media
import asset_registry
import media as cli

BY = "https://creativecommons.org/licenses/by/4.0/"
IMAGE = "https://upload.wikimedia.org/wikipedia/commons/a/a0/Moon.jpg"
PAGE = "https://commons.wikimedia.org/wiki/File:Moon.jpg"


def payload(**data):
    return "application/json", json.dumps(data).encode()


def commons(code="CC BY 4.0", url=BY):
    fields = dict(Artist="<a>Survey</a>", LicenseShortName=code, LicenseUrl=url)
    info = dict(url=IMAGE, mime="image/jpeg", descriptionurl=PAGE,
                extmetadata={k: {"value": v} for k, v in fields.items()})
    return payload(query={"pages": {"12": {"title": "File:Moon.jpg", "imageinfo": [info]}}})


def openverse():
    return payload(results=[dict(title="Moon", creator="Observer", url=IMAGE,
                                 foreign_landing_url=PAGE, license="by", license_url=BY)])


class Sources(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        for cache in (media._CACHE, media._BLOBS, media._LAST):
            cache.clear()
            self.addCleanup(cache.clear)
        self.sleep = self.enterContext(patch.object(media.time, "sleep"))
        self.enterContext(patch.dict(os.environ, {"PEXELS_API_KEY": "", "PIXABAY_API_KEY": "",
                                                 "WUYONG_MEDIA_ALLOW_TUN_FAKE_IP": ""}))

    @patch.object(media, "_request")
    def test_busy_then_fallback(self, request):
        busy = payload(error={"code": "cirrussearch-too-busy-error"})
        request.side_effect = [busy, busy, openverse(), payload(collection={"items": []})]
        found = media.search("moon", "image", ["wikimedia"], 2)
        self.sleep.assert_called_once_with(1)
        self.assertEqual(found["sources"]["wikimedia"]["reason"], "busy")
        self.assertEqual(found["results"][0]["source"], "openverse")
        self.assertIn("page_size=10", request.call_args_list[2].args[1])

    @patch.object(media, "_request")
    def test_commons_download_cache_and_tampering(self, request):
        request.side_effect = [commons(), ("image/jpeg", b"fixture")]
        candidate = media.search("moon", "image", ["wikimedia"], 1)["results"][0]
        self.assertEqual(candidate["author"], "Survey")
        self.assertEqual(candidate["license"], "CC-BY-4.0")
        path, meta = media.download(candidate, "cache")
        self.assertEqual(meta["license_url"], BY)
        self.assertEqual(path.suffix, ".jpg")
        self.assertEqual(media.download(candidate, "cache"), (path, meta))
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "integrity"):
            media.download(candidate, "cache")
        with self.assertRaises(ValueError):
            media.download(json.loads(json.dumps(candidate)), "cache")
        candidate["url"] = "https://upload.wikimedia.org/unrelated"
        with self.assertRaisesRegex(ValueError, "fresh"):
            media.download(candidate, "cache")
        self.assertEqual(request.call_count, 2)

    @patch.object(media, "_request")
    def test_missing_restricted_and_conflicting_licenses(self, request):
        for code, url in (("CC BY-SA 4.0", BY), ("CC0", BY), ("Public domain", BY),
                          ("CC BY 4.0", ""), ("CC BY-NC", "https://creativecommons.org/licenses/by-nc/4.0/")):
            request.return_value = commons(code, url)
            self.assertFalse(media.search(code + url, "image", ["wikimedia"])["results"])
        request.return_value = commons("Public domain", "")
        result = media.search("moon", "image", ["wikimedia"])["results"][0]
        self.assertTrue(result["downloadable"])
        with self.assertRaises(ValueError):
            media.validate_license("wikimedia", "CC-BY-4.0", BY + "invalid")

    @patch.object(media, "_request")
    def test_archive_search_and_item_metadata(self, request):
        request.side_effect = [
            payload(response={"docs": [{"identifier": "m01"}, {"identifier": "m02"}]}),
            payload(metadata={"identifier": "m01", "creator": "A"}, files=[{"name": "m01.mp4"}]),
            payload(metadata={"identifier": "m02", "creator": "B", "licenseurl": BY},
                    files=[{"name": "Open Moon.mp4"}])]
        rows = media.search("moon", "video", ["internet_archive"])["results"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://archive.org/download/m02/Open%20Moon.mp4")

    @patch.object(media, "_request")
    def test_nasa_public_domain_requires_explicit_grant(self, request):
        data = dict(nasa_id="Moon", title="Moon", media_type="video", photographer="NASA")
        request.side_effect = [
            payload(collection={"items": [{"data": [dict(data, photographer="NASA/Third Party")]},
                                           {"data": [dict(data, rights="Public domain")]},
                                           {"data": [dict(data, nasa_id="Moon2", description="Public domain music")]}]}),
            payload(collection={"items": [{"href": "https://images-assets.nasa.gov/video/Moon/a.mp4"}]}),
            payload(collection={"items": [{"href": "https://images-assets.nasa.gov/video/Moon2/b.mp4"}]})]
        rows = media.search("moon", "video", ["nasa"])["results"]
        self.assertEqual([r["downloadable"] for r in rows], [True, False])
        with self.assertRaises(ValueError):
            media.download(rows[1], "cache")

    @patch.object(media, "_request")
    def test_optional_keys_unavailable_and_failure_sanitized(self, request):
        request.side_effect = [openverse(), commons(), payload(collection={"items": []})]
        found = media.search("moon", "image", ["pexels", "pixabay"])
        for name in ("pexels", "pixabay"):
            self.assertEqual(found["sources"][name]["status"], "unavailable")
        self.assertTrue(found["results"])
        credential = "synthetic-test-value"
        os.environ.update(PEXELS_API_KEY=credential, PIXABAY_API_KEY=credential)
        request.side_effect = [OSError(credential), payload(hits=[], echo=credential)]
        found = media.search("moon", "image", ["pexels", "pixabay"], cache_dir="preview")
        self.assertNotIn(credential, json.dumps(found))
        self.assertEqual(list(Path("preview").iterdir()), [])
        self.assertEqual(found["sources"]["pixabay"]["reason"], "unsafe_payload")

    @patch.object(media, "_request")
    def test_optional_proprietary_previews_by_default(self, request):
        os.environ.update(PEXELS_API_KEY="synthetic-p", PIXABAY_API_KEY="synthetic-q")
        request.side_effect = [
            payload(photos=[dict(src={"large2x": "https://images.pexels.com/photos/1/a.jpg"},
                                 photographer="A", url="https://www.pexels.com/photo/1")]),
            payload(hits=[dict(tags="moon", largeImageURL="https://pixabay.com/get/a.jpg", user="B",
                               pageURL="https://pixabay.com/photos/1")])]
        result = media.search("moon", "image", ["pexels", "pixabay"], cache_dir="cache")
        self.assertEqual(len(result["results"]), 2)
        for row in result["results"]:
            self.assertFalse(row["downloadable"])
            with self.assertRaises(ValueError):
                media.download(row, "cache")
        media._CACHE.clear()
        self.assertEqual(len(media.search("moon", "image", ["pixabay"], cache_dir="cache")["results"]), 1)
        self.assertNotIn("synthetic-", json.dumps(result))
        self.assertNotIn("synthetic-", next(Path("cache").iterdir()).read_text())
        self.assertEqual(request.call_count, 2)

    def test_terms_are_exact_and_require_explicit_confirmation(self):
        for source, (license_name, url) in media.TERMS.items():
            for disabled in (False, 1, "true"):
                with self.assertRaisesRegex(ValueError, "provider_terms_confirmation_required"):
                    media.validate_license(source, license_name, url, confirm_provider_terms=disabled)
            media.validate_license(source, license_name, url, confirm_provider_terms=True)
            for invalid in ((license_name + " ", url), (license_name, url + "?other"), ("CC-BY-4.0", BY)):
                with self.assertRaises(ValueError):
                    media.validate_license(source, *invalid, confirm_provider_terms=True)

    @patch.object(media, "_request")
    def test_cli_terms_and_audit(self, request):
        os.environ["PEXELS_API_KEY"] = "synthetic-p"
        request.side_effect = [
            payload(photos=[dict(src={"large2x": "https://images.pexels.com/photos/1/a.jpg"},
                                 photographer="A", url="https://www.pexels.com/photo/1")]),
            ("image/jpeg", b"fixture")]
        common = ["--sources", "pexels", "--allow-tun-fake-ip", "--limit", "1"]
        self.enterContext(patch.object(cli, "configure"))
        self.enterContext(patch.object(asset_registry, "_decode", return_value=dict(
            width=2, height=2, codec="mjpeg", duration_us=0)))
        output = self.enterContext(patch("builtins.print"))
        with patch.object(sys, "argv", ["media.py", "search-assets", "moon", *common]):
            cli.main()
        result = json.loads(output.call_args.args[0])["results"][0]
        self.assertTrue(result["provider_terms_confirmation_required"])
        args = ["media.py", "fetch-assets", "moon", "ledger", "--id", result["id"], *common]
        with patch.object(sys, "argv", args), self.assertRaisesRegex(ValueError, "provider_terms_confirmation_required"):
            cli.main()
        self.assertFalse(Path("ledger").exists())
        self.assertEqual(request.call_count, 1)
        with patch.object(sys, "argv", args + ["--confirm-provider-terms"]):
            cli.main()
        self.assertTrue(all(call.kwargs["allow_tun_fake_ip"] for call in request.call_args_list))
        self.assertNotIn("synthetic-p", str(output.call_args_list))
        record = json.loads(Path("ledger/assets.json").read_text())["items"][0]
        self.assertIs(record["provider_terms_confirmed"], True)
        credits = Path("ledger/credits.md").read_text()
        for value in (*media.TERMS["pexels"], "provider_terms_confirmed  true"):
            self.assertIn(value, credits)
        asset_registry.validate_record(record)
        for edit in ({"provider_terms_confirmed": False}, {"provider_terms_confirmed": 1},
                     {"license": "Public Domain"}, {"license_url": BY}, {"source_url": PAGE}):
            with self.assertRaises(ValueError):
                asset_registry.validate_record(dict(record, **edit))
        del record["provider_terms_confirmed"]
        with self.assertRaisesRegex(ValueError, "provider_terms_confirmation_required"):
            asset_registry.validate_record(record)
        with self.assertRaisesRegex(ValueError, "Invalid assets"):
            asset_registry.timeline._check("assets", dict(schema_version=1, items=[record]))

    @patch.object(media, "_request")
    def test_pixabay_preview_is_not_download_evidence(self, request):
        os.environ["PIXABAY_API_KEY"] = "synthetic-q"
        row = dict(id=6, tags="moon", largeImageURL="https://pixabay.com/get/a.jpg",
                   user="B", pageURL="https://pixabay.com/photos/1")
        request.side_effect = [payload(hits=[row]), payload(hits=[dict(row, user="Other")]),
                               payload(hits=[row]), ("image/jpeg", b"fixture")]
        media.search("moon", "image", ["pixabay"], cache_dir="preview")
        media._CACHE.clear()
        item = media.search("moon", "image", ["pixabay"], cache_dir="preview")["results"][0]
        self.assertTrue(item.from_disk)
        with self.assertRaisesRegex(ValueError, "fresh"):
            media.download(dict(item, provider_terms_confirmed=True), "cache", confirm_provider_terms=True)
        with self.assertRaisesRegex(ValueError, "Unverified preview"):
            media.download(item, "cache", confirm_provider_terms=True)
        self.assertEqual(request.call_count, 2)
        self.assertIn("id=6", request.call_args.args[1])
        self.assertNotIn("synthetic-q", request.call_args.args[1])
        media._CACHE.clear()
        _, evidence = media.download(item, "cache", confirm_provider_terms=True)
        self.assertIs(evidence["provider_terms_confirmed"], True)
        with self.assertRaisesRegex(ValueError, "provider_terms_confirmation_required"):
            media.download(item, "cache")
        item["provider_terms_confirmed"] = True
        with self.assertRaisesRegex(ValueError, "fresh"):
            media.download(item, "cache")

    @patch.object(socket, "getaddrinfo")
    def test_tun_is_opt_in_for_allowlisted_hosts_and_exclusive_address_range(self, dns):
        def addr(ip):
            family = socket.AF_INET6 if ":" in ip else socket.AF_INET
            return (family, socket.SOCK_STREAM, 6, "", (ip, 443))

        host = "api.polyhaven.com"
        dns.return_value = [addr("198.18.0.1"), addr("198.19.255.254")]
        with self.assertRaisesRegex(ValueError, "tun_fake_ip_blocked"):
            media._resolve(host)
        self.assertEqual(media._resolve(host, True), dns.return_value[0])
        with patch.dict(os.environ, WUYONG_MEDIA_ALLOW_TUN_FAKE_IP="1"):
            self.assertEqual(media._resolve("cdn.pixabay.com"), dns.return_value[0])
            with self.assertRaises(ValueError):
                media._resolve(host + ".invalid")
        for other in ("8.8.8.8", "10.0.0.1", "127.0.0.1", "100.64.0.1", "169.254.169.254",
                      "192.0.2.1", "::ffff:8.8.8.8", "64:ff9b::808:808", "64:ff9b:1::2",
                      "2001:0::1", "2002:0808:0808::1", "fd00::1", "fe80::1", "ff02::1",
                      "fec0::1", "3fff::1", "192.88.99.1", "192.0.0.8"):
            dns.return_value = [addr("198.18.0.1"), addr(other)]
            with self.assertRaises(ValueError):
                media._resolve(host, True)
            if other != "8.8.8.8":
                dns.return_value = [addr(other)]
                with self.assertRaisesRegex(ValueError, "nonpublic_address"):
                    media._resolve(host, True)

    @patch.object(media, "_Connection")
    def test_pixabay_query_separator_and_polyhaven_redirect_guard(self, connect):
        reply = connect.return_value.getresponse.return_value
        reply.status = 302
        reply.getheader.return_value = "/elsewhere"
        for query, separator in (("", "?"), ("?q=moon", "&")):
            with self.assertRaisesRegex(ValueError, "^redirect_denied$"):
                media._request("pixabay", "https://pixabay.com/api/" + query, "json", "synthetic-q")
            self.assertEqual(connect.return_value.request.call_args.args[1],
                             "/api/" + query + separator + "key=synthetic-q")
        for host, kind in (("api.polyhaven.com", "json"), ("dl.polyhaven.org", "polyhaven")):
            with self.assertRaisesRegex(ValueError, "^redirect_denied$"):
                media._request("polyhaven", f"https://{host}/file", kind)
        self.assertEqual(connect.call_count, 4)
        reply.getheader.side_effect = {"Content-Type": "application/gltf-buffer",
                                       "Content-Length": str((128 << 20) + 1)}.get
        with self.assertRaisesRegex(ValueError, "invalid_size"):
            media._read(reply, "polyhaven")

    def test_hosts_mime_size_and_nonpublic_dns(self):
        for url in ("http://upload.wikimedia.org/unsafe", "https://upload.wikimedia.org@localhost/",
                    "https://upload.wikimedia.org.evil.invalid/a", "https://upload.wikimedia.org:8443/a"):
            with self.assertRaises(ValueError):
                media._destination(url, "wikimedia", "image")
        for addr in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "198.18.0.2", "::1", "::ffff:127.0.0.1"):
            rows = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, 443)) for host in ("8.8.8.8", addr)]
            with patch.object(socket, "getaddrinfo", return_value=rows), self.assertRaises(ValueError):
                media._resolve("upload.wikimedia.org")
        for fields in ({"Content-Type": "text/html"}, {"Content-Type": "image/png", "Content-Length": "99999999"}):
            reply = Mock()
            reply.getheader.side_effect = fields.get
            with self.assertRaises(ValueError):
                media._read(reply, "image")
            reply.read.assert_not_called()

    def test_429_and_private_credentials(self):
        with patch.object(media, "_Connection") as connect:
            reply = connect.return_value.getresponse.return_value
            reply.status = 429
            reply.getheader.return_value = "3"
            with self.assertRaisesRegex(ValueError, "rate_limited"):
                media._cached_request("pexels", "https://api.pexels.com/v1/search", "json", "test")
            self.assertEqual(connect.call_count, 2)
            self.sleep.assert_any_call(3)
            reply.status = 302
            reply.getheader.return_value = "https://api.pexels.com/somewhere"
            with self.assertRaisesRegex(ValueError, "redirect_denied"):
                media._request("pexels", "https://api.pexels.com/v1/search", "json", "test")
            self.assertEqual(connect.call_count, 3)

    @patch.object(media, "_Connection")
    def test_interruption_retries_once_but_tls_failure_never_retries(self, connect):
        request = connect.return_value.request
        request.side_effect = [ConnectionResetError("synthetic-q"), TimeoutError("synthetic-q"),
                               ssl.SSLCertVerificationError("synthetic-q")]
        args = ("pixabay", "https://pixabay.com/api/", "json", "synthetic-q")
        with self.assertRaisesRegex(ValueError, "^request_timeout$"):
            media._cached_request(*args)
        self.sleep.assert_any_call(1)
        with self.assertRaisesRegex(ValueError, "^tls_verification_failed$"):
            media._cached_request(*args)
        self.assertEqual(request.call_count, 3)

    def test_allowed_tun_preserves_sni_and_rechecks_redirect_dns(self):
        record = lambda ip: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))]
        first = Mock(status=302)
        first.getheader.return_value = "/other"
        with patch.object(media.socket, "getaddrinfo", side_effect=[record("198.18.0.1"), record("10.1.1.1")]), \
                patch.object(media.socket, "socket") as transport, \
                patch.object(media.ssl.SSLContext, "wrap_socket") as wrap, \
                patch.object(media._Connection, "getresponse", return_value=first):
            with self.assertRaisesRegex(ValueError, "nonpublic_address"):
                media._request("wikimedia", IMAGE, "image", allow_tun_fake_ip=True)
            raw = transport.return_value.__enter__.return_value
            raw.connect.assert_called_once_with(("198.18.0.1", 443))
            wrap.assert_called_once_with(raw, server_hostname="upload.wikimedia.org")

    def test_redirect_checks_host_and_pins_socket(self):
        host = "upload.wikimedia.org"
        context = Mock()
        endpoint = ("8.8.8.8", 443)
        with patch.object(media.socket, "socket") as sock, patch.object(media, "_resolve",
                return_value=(socket.AF_INET, socket.SOCK_STREAM, 6, "", endpoint)):
            context.post_handshake_auth = False
            conn = media._Connection(host, 443, timeout=12, context=context)
            conn.connect()
            raw = sock.return_value.__enter__.return_value
            raw.connect.assert_called_once_with(endpoint)
            context.wrap_socket.assert_called_once_with(raw, server_hostname=host)
        with patch.object(media, "_Connection") as connect:
            response = connect.return_value.getresponse.return_value
            response.status = 302
            response.getheader.return_value = "https://localhost/path"
            with self.assertRaises(ValueError):
                media._request("wikimedia", IMAGE, "image")
            self.assertEqual(connect.call_count, 1)
            context = connect.call_args.kwargs["context"]
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)

    def test_redirect_rechecks_dns_on_every_connection(self):
        addr = lambda ip: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))]
        first = Mock(status=302)
        first.getheader.return_value = "https://upload.wikimedia.org/allowed"
        with patch.object(media.socket, "getaddrinfo", side_effect=[addr("8.8.8.8"), addr("127.0.0.1")]) as dns, \
                patch.object(media.socket, "socket") as transport, \
                patch.object(media.ssl.SSLContext, "wrap_socket") as wrap, \
                patch.object(media._Connection, "getresponse", return_value=first):
            with self.assertRaisesRegex(ValueError, "nonpublic_address"):
                media._request("wikimedia", IMAGE, "image")
            self.assertEqual(dns.call_count, 2)
            self.assertEqual(transport.call_count, 1)
            self.assertEqual(wrap.call_count, 1)


if __name__ == "__main__":
    unittest.main()
