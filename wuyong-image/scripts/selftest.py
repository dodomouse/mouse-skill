#!/usr/bin/env python3
"""Offline image-boundary tests. Fixtures and mocks are not generation evidence."""
from __future__ import annotations

import base64
import binascii
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zlib

sys.dont_write_bytecode = True
import image_runtime as runtime


ROOT = Path(__file__).resolve().parent


def png(red=10, *, alpha=255, width=2, height=2):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", binascii.crc32(kind + body) & 0xffffffff)
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    row = b"\0" + bytes((red, 20, 30, alpha)) * width
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(row * height)) + chunk(b"IEND", b"")


class ImageTests(unittest.TestCase):
    def setUp(self):
        artifacts = Path.cwd() / "codex_artifact/image-runtime-selftest"
        artifacts.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="wuyong-image-test-", dir=artifacts)
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.source = self.workspace / "reference.png"
        self.source.write_bytes(png())

    def request(self, **kwargs):
        options = {"operation": "generate", "prompt": "A small mouse icon", "output": "result.png", **kwargs}
        return runtime.prepare(self.workspace, **options)

    def authorization(self, actions=frozenset({"external_cost"})):
        # Real canonical host-only object, used solely with mocked transport.
        # This synthetic instruction is not authorization for a real API call.
        engine = runtime.get_policy_engine()
        self.assertIsNotNone(engine, "canonical Policy engine required for authorization boundary tests")
        return engine.AuthorizationContext(authorized_actions=actions,
            authorization_source="explicit_current_user_request",
            instruction_sha256=runtime.sha(b"unit protocol fixture only; never send a real API request"))

    def test_preparation_is_not_generation_and_missing_host_is_unavailable(self):
        request = self.request(size="square", style="realistic")
        self.assertEqual(request["status"], "prepared")
        self.assertEqual(request["tool"], "image_gen__imagegen")
        self.assertEqual(
            request["host_backends"],
            {
                "codex": {"generate_tool": "image_gen__imagegen", "inspect_tool": "view_image"},
                "claude-code": {"generate_tool": "mcp_or_authorized_api", "inspect_tool": "Read"},
                "gemini": {"generate_tool": "image-generator", "inspect_tool": "read_file"},
            },
        )
        self.assertEqual(set(request["tool_arguments"]), {"prompt", "transparent_background"})
        self.assertNotIn("num_last_images_to_include", request["tool_arguments"])
        self.assertEqual(runtime.execute_host(request)["status"], "unavailable")
        self.assertFalse((self.workspace / "result.png").exists())

    def test_multi_host_tools_and_host_backends_validation(self):
        for index, tool_name in enumerate(("image_gen__imagegen", "image-generator", "mcp-imagegen")):
            output_name = f"host-{index}.png"
            prepared = self.request(tool=tool_name, output=output_name)
            self.assertEqual(prepared["tool"], tool_name)
            self.assertEqual(set(prepared["tool_arguments"]), {"prompt", "transparent_background"})
            self.assertIs(runtime.validate_request(prepared), prepared)
            receipt = runtime.receive(prepared, png(30 + index), backend="host-imagegen")
            self.assertEqual(receipt["status"], "artifact_verified")
            self.assertEqual(receipt["backend"], "host-imagegen")
        with self.assertRaisesRegex(runtime.ImageError, "unsupported Host image tool"):
            self.request(tool="unknown-tool", output="bad-tool.png")
        bad_tool = self.request(output="rehashed-bad-tool.png")
        bad_tool.pop("request_sha256")
        bad_tool["tool"] = "unknown-tool"
        bad_tool["request_sha256"] = runtime.sha(runtime.stable(bad_tool))
        with self.assertRaisesRegex(runtime.ImageError, "invalid prepared Host request"):
            runtime.validate_request(bad_tool)
        bad_backends = self.request(output="rehashed-bad-backends.png")
        bad_backends.pop("request_sha256")
        bad_backends["host_backends"]["gemini"]["inspect_tool"] = "wrong_tool"
        bad_backends["request_sha256"] = runtime.sha(runtime.stable(bad_backends))
        with self.assertRaisesRegex(runtime.ImageError, "invalid prepared Host backends"):
            runtime.validate_request(bad_backends)

    def test_real_file_ingestion_and_data_url_execution_contract(self):
        request = self.request(exact_size="2x2")
        calls = []
        def callback(arguments):
            calls.append(arguments)
            return {"image_url": "data:image/png;base64," + base64.b64encode(png()).decode("ascii")}
        receipt = runtime.execute_host(request, callback)
        self.assertEqual(calls, [request["tool_arguments"]])
        self.assertEqual(receipt["status"], "artifact_verified")
        self.assertEqual(receipt["sha256"], runtime.sha((self.workspace / "result.png").read_bytes()))
        self.assertEqual((receipt["width"], receipt["height"]), (2, 2))
        self.assertEqual(receipt["visual_quality"], "unverified")
        self.assertIn("not cryptographic", receipt["backend_call_identity"])

    def test_edits_bind_fresh_references_and_reject_unchanged_output(self):
        request = self.request(operation="edit", references=["reference.png"])
        self.assertEqual(request["tool_arguments"]["referenced_image_paths"], [str(self.source)])
        with self.assertRaisesRegex(runtime.ImageError, "unchanged"):
            runtime.receive(request, png(), backend="host-imagegen")
        self.source.write_bytes(png(40))
        call = mock.Mock()
        with self.assertRaisesRegex(runtime.ImageError, "changed"):
            runtime.execute_host(request, call)
        call.assert_not_called()
        request = self.request(operation="edit", references=["reference.png"])
        receipt = runtime.receive(request, png(80), backend="host-imagegen")
        self.assertEqual(receipt["reference_sha256"], [runtime.sha(png(40))])
        self.assertEqual(self.source.read_bytes(), png(40))

    def test_actual_alpha_and_exact_dimensions_are_enforced(self):
        self.assertFalse(runtime.image_info(png())["has_transparency"])
        info = runtime.image_info(png(alpha=0))
        self.assertTrue(info["has_transparency"])
        self.assertEqual(info["transparent_pixels"], 4)
        with self.assertRaisesRegex(runtime.ImageError, "transparency"):
            runtime.receive(self.request(transparent=True), png(), backend="host-imagegen")
        with self.assertRaisesRegex(runtime.ImageError, "dimensions"):
            runtime.receive(self.request(exact_size="3x3"), png(), backend="host-imagegen")
        self.assertFalse((self.workspace / "result.png").exists())
        receipt = runtime.receive(self.request(transparent=True), png(alpha=128), backend="host-imagegen")
        self.assertTrue(receipt["has_transparency"])

    def test_format_checksums_and_pixel_budgets_reject_fake_or_bad_images(self):
        for data in (b"<svg>placeholder</svg>", b"https://example.test/image.png", png()[:-3], png()[:32] + b"bad"):
            with self.subTest(bytes=len(data)), self.assertRaises((runtime.ImageError, zlib.error)):
                runtime.image_info(data)
        damaged = bytearray(png())
        damaged[29] ^= 1
        with self.assertRaisesRegex(runtime.ImageError, "checksum"):
            runtime.image_info(bytes(damaged))
        with mock.patch.object(runtime, "MAX_PIXELS", 3):
            with self.assertRaisesRegex(runtime.ImageError, "pixel budget"):
                runtime.image_info(png())
        with self.assertRaisesRegex(runtime.ImageError, "format"):
            runtime.receive(self.request(output="result.jpg"), png(), backend="host-imagegen")

    def test_path_prompt_reference_count_and_digest_boundaries(self):
        for options in (
            {"output": "../outside.png"}, {"output": "reference.png"}, {"operation": "edit"},
            {"prompt": ""}, {"prompt": "x" * (runtime.MAX_PROMPT_BYTES + 1)},
            {"transparent": "yes"}, {"references": ["reference.png"] * 6}, {"exact_size": "9000x9000"},
        ):
            with self.subTest(options=list(options)), self.assertRaises(runtime.ImageError):
                self.request(**options)
        request = self.request()
        request["output"] = str(self.workspace / "tampered.png")
        with self.assertRaisesRegex(runtime.ImageError, "digest"):
            runtime.validate_request(request)
        for response in ({"prompt": "only text"}, {"image_url": "https://example.test/no-file.png"}):
            with self.assertRaisesRegex(runtime.ImageError, "artifact"):
                runtime.execute_host(self.request(), lambda _args: response)

    def test_symlink_reference_and_output_parents_are_rejected(self):
        link = self.workspace / "linked.png"
        try:
            link.symlink_to(self.source)
        except (OSError, NotImplementedError):
            self.skipTest("host does not allow symlink fixtures")
        with self.assertRaisesRegex(runtime.ImageError, "links"):
            self.request(operation="edit", references=["linked.png"])
        directory = self.workspace / "alias"
        directory.symlink_to(self.workspace, target_is_directory=True)
        with self.assertRaisesRegex(runtime.ImageError, "links"):
            self.request(output="alias/result.png")

    def test_api_requires_authorization_and_credentials_without_logging_them(self):
        request = self.request()
        transport = mock.Mock()
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(runtime.execute_api(request, model="explicit-model", transport=transport)["status"], "unavailable")
            self.assertEqual(runtime.execute_api(request, model="explicit-model", authorization_context=True, transport=transport)["status"], "unavailable")
            self.assertEqual(runtime.execute_api(request, model="explicit-model", authorization_context={"authorized_actions": ["external_cost"]}, transport=transport)["status"], "unavailable")
            self.assertEqual(runtime.execute_api(request, model="explicit-model", authorization_context=self.authorization(), transport=transport)["status"], "unavailable")
            with self.assertRaises(TypeError):
                runtime.execute_api(request, model="explicit-model", authorized=True, transport=transport)
        transport.assert_not_called()
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "fixture-key-not-a-real-credential"}, clear=True):
            for base_url in ("http://api.openai.com/v1", "https://example.test/v1", "https://api.openai.com.evil.test/v1",
                             "https://api.openai.com/v1?next=x", "https://api.openai.com:444/v1", "https://user@api.openai.com/v1"):
                with self.subTest(url=base_url), self.assertRaisesRegex(runtime.ImageError, "fixed"):
                    runtime.execute_api(request, model="m", base_url=base_url, authorization_context=self.authorization(), transport=transport)
        transport.assert_not_called()

    def test_api_canonical_denial_and_missing_engine_stop_before_transport(self):
        transport = mock.Mock()
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "fixture-key-not-a-real-credential"}, clear=True):
            denied = runtime.execute_api(self.request(), model="m", authorization_context=self.authorization(frozenset()), transport=transport)
            self.assertEqual(denied["status"], "unavailable")
            self.assertNotEqual(denied["api_authorization"]["decision"]["decision"], "allow")
            context = self.authorization()
            with mock.patch.object(runtime, "POLICY_ENGINE_PATH", self.workspace / "missing-engine.py"):
                absent = runtime.execute_api(self.request(), model="m", authorization_context=context, transport=transport)
                self.assertEqual(absent["status"], "unavailable")
                self.assertIn("unavailable", absent["reason"])
        transport.assert_not_called()
        self.assertFalse((self.workspace / "result.png").exists())

    def test_api_generation_and_multipart_edit_are_executable_with_mock_transport(self):
        seen = []
        def transport(request, timeout):
            seen.append(request)
            return io.BytesIO(json.dumps({"data": [{"b64_json": base64.b64encode(png(99)).decode("ascii")}]}).encode())
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "fixture-key-not-a-real-credential"}, clear=True):
            context = self.authorization()
            generated = runtime.execute_api(self.request(), model="explicit-model", authorization_context=context, transport=transport)
            edit = self.request(operation="edit", references=["reference.png"], output="edited.png")
            edited = runtime.execute_api(edit, model="explicit-model", authorization_context=context, transport=transport)
        self.assertEqual(seen[0].full_url, "https://api.openai.com/v1/images/generations")
        self.assertEqual(json.loads(seen[0].data)["model"], "explicit-model")
        self.assertTrue(seen[1].full_url.endswith("/images/edits"))
        self.assertIn(b'name="image[]"', seen[1].data)
        self.assertIn(png(), seen[1].data)
        self.assertNotIn("fixture-key", json.dumps([generated, edited]))
        for receipt, sent in zip((generated, edited), seen):
            bound = receipt["api_authorization"]
            self.assertEqual(bound["endpoint"], sent.full_url)
            self.assertEqual(bound["model"], "explicit-model")
            self.assertEqual(bound["request_sha256"], receipt["request_sha256"])
            self.assertEqual(bound["decision"]["decision"], "allow")
            self.assertEqual(bound["decision"]["authorization_instruction_sha256"], context.instruction_sha256)
            self.assertEqual(receipt["api_transport"], "caller_supplied")

    def test_api_generate_with_references_rejects_before_credentials_or_transport(self):
        request = self.request(references=["reference.png"])
        context = self.authorization()
        transport = mock.Mock(side_effect=AssertionError("API transport must not run"))
        with mock.patch.object(runtime, "_api_authorization", side_effect=AssertionError("must reject before API authorization")), \
                mock.patch.object(runtime.os.environ, "get", side_effect=AssertionError("credentials must not be read")):
            with self.assertRaisesRegex(runtime.ImageError, "prepare an edit request"):
                runtime.execute_api(request, model="explicit-model", authorization_context=context, transport=transport)
        transport.assert_not_called()
        self.assertFalse((self.workspace / "result.png").exists())
        # This restriction belongs to the standard API, not the real Host tool.
        seen = []
        receipt = runtime.execute_host(request, lambda arguments: (seen.append(arguments)
            or {"image_url": "data:image/png;base64," + base64.b64encode(png(99)).decode("ascii")}))
        self.assertEqual(seen[0]["referenced_image_paths"], [str(self.source)])
        self.assertEqual(receipt["backend"], "host-imagegen")

    def test_api_cli_flags_cannot_construct_trusted_authority(self):
        request_path = self.workspace / "request.json"
        request_path.write_bytes(runtime.stable(self.request()))
        command = [sys.executable, "-X", "utf8", "-B", str(ROOT / "image_runtime.py"), "api", "--request", str(request_path), "--model", "explicit-model"]
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "OPENAI_API_KEY": "fixture-key-not-a-real-credential"}
        result = subprocess.run(command, capture_output=True, encoding="utf-8", env=env, timeout=30)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["status"], "unavailable")
        result = subprocess.run(command + ["--allow-api-network"], capture_output=True, encoding="utf-8", env=env, timeout=30)
        self.assertEqual(result.returncode, 2)
        self.assertFalse((self.workspace / "result.png").exists())

    def test_authorized_request_is_frozen_and_edit_bytes_are_rechecked_before_send(self):
        request = self.request()
        original_prompt = request["tool_arguments"]["prompt"]
        context = self.authorization()
        engine = runtime.get_policy_engine()
        evaluate = engine.evaluate_trusted_policy_decision
        seen = []
        def transport(sent, timeout):
            seen.append(sent)
            return io.BytesIO(json.dumps({"data": [{"b64_json": base64.b64encode(png(99)).decode("ascii")}]}).encode())
        def mutate_caller(policy_request, auth):
            decision = evaluate(policy_request, auth)
            request["tool_arguments"]["prompt"] = "An unbound concurrent change"
            return decision
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "fixture-key-not-a-real-credential"}, clear=True), \
                mock.patch.object(engine, "evaluate_trusted_policy_decision", side_effect=mutate_caller):
            runtime.execute_api(request, model="explicit-model", authorization_context=context, transport=transport)
        self.assertEqual(json.loads(seen[0].data)["prompt"], original_prompt)
        edit = self.request(operation="edit", references=["reference.png"], output="edited.png")
        def change_reference(policy_request, auth):
            decision = evaluate(policy_request, auth)
            self.source.write_bytes(png(88))
            return decision
        blocked_transport = mock.Mock()
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "fixture-key-not-a-real-credential"}, clear=True), \
                mock.patch.object(engine, "evaluate_trusted_policy_decision", side_effect=change_reference):
            with self.assertRaisesRegex(runtime.ImageError, "changed before"):
                runtime.execute_api(edit, model="explicit-model", authorization_context=context, transport=blocked_transport)
        blocked_transport.assert_not_called()

    def test_copied_runtime_cli_is_independent_utf8_and_has_no_implicit_writes(self):
        copied = self.workspace / "copy"
        copied.mkdir()
        tool = copied / "image_runtime.py"
        shutil.copyfile(ROOT / "image_runtime.py", tool)
        env = {key: value for key, value in os.environ.items() if key.upper() not in {"PYTHONUTF8", "PYTHONIOENCODING"}}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        command = [sys.executable, "-X", "utf8=0", "-B", str(tool), "prepare", "--workspace", str(self.workspace),
                   "--operation", "generate", "--prompt", "鼠标 😀", "--output", "result.png"]
        completed = subprocess.run(command, capture_output=True, env=env, timeout=30)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout.decode("utf-8"))
        self.assertEqual(result["status"], "prepared")
        self.assertFalse((self.workspace / "result.png").exists())
        self.assertEqual([path.name for path in copied.iterdir()], ["image_runtime.py"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
