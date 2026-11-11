#!/usr/bin/env python3
"""Verified Moli fetch and owned loopback CDP sessions; no runtime installation."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import uuid
import threading
import time
import urllib.parse
import urllib.request

WIZARD = Path(__file__).resolve().parents[2]
MAX_OUTPUT = 8 * 1024 * 1024


class BrowserError(RuntimeError):
    pass


class BrowserCleanupError(BrowserError):
    pass


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def resolve(install_root):
    resolver = _load(WIZARD / 'internal-runtime/provider-hub/provider_resolver.py', '_moli_resolver')
    runtime = resolver.resolve_provider(Path(install_root), 'moli')
    if runtime.get('execution_protocol') == 'fixture-json-v1' or runtime.get('interpreter'):
        raise BrowserError('Moli browser execution requires the verified native release')
    return runtime


@contextmanager
def _private_state(workspace_root):
    workspace = Path(os.path.abspath(workspace_root))
    # Reuse the descriptor/handle-bound artifact writer and owned-exec launcher.
    paths = _load(WIZARD / 'internal-runtime/local-search/xerj_search.py', '_moli_owned_artifacts')
    artifacts = paths._ArtifactRun(workspace)
    artifacts.name = 'moli-browser-' + uuid.uuid4().hex
    artifacts.path = artifacts.artifact / artifacts.name
    cleanup_allowed = True
    try:
        artifacts.create()
        for name in ('home', 'tmp', 'profile'):
            artifacts.directory(name)
        env = {key: value for key, value in os.environ.items()
               if key in {'PATH', 'SystemRoot', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT', 'LANG', 'LC_ALL', 'SSL_CERT_FILE', 'SSL_CERT_DIR'}}
        env.update(HOME='../home', USERPROFILE='../home', TMPDIR='../tmp', TMP='../tmp', TEMP='../tmp',
                   XDG_CONFIG_HOME='../home', XDG_CACHE_HOME='../home', APPDATA='../home', LOCALAPPDATA='../home')
        yield artifacts, env
    except BrowserCleanupError:
        cleanup_allowed = False
        raise
    finally:
        try:
            if cleanup_allowed:
                artifacts.cleanup()
        finally:
            artifacts.close()


class _Process:
    def __init__(self, argv, cwd, env):
        containment = _load(WIZARD / 'scripts/wuyong_process_containment.py', '_moli_containment')
        self.process = containment.spawn_contained(argv, cwd=cwd, env=env,
                                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.output = [bytearray(), bytearray()]
        self.overflow = False
        self.threads = []
        for index, stream in enumerate((self.process.stdout, self.process.stderr)):
            def consume(index=index, stream=stream):
                try:
                    while True:
                        chunk = stream.read1(4096) if hasattr(stream, 'read1') else stream.read(4096)
                        if not chunk:
                            break
                        remaining = MAX_OUTPUT - len(self.output[index])
                        self.output[index].extend(chunk[:max(0, remaining)])
                        if len(chunk) > remaining:
                            self.overflow = True
                finally:
                    stream.close()
            thread = threading.Thread(target=consume, daemon=True)
            thread.start()
            self.threads.append(thread)

    def close(self):
        try:
            self.process.terminate_tree()
            self.process.wait(timeout=6)
            for thread in self.threads:
                thread.join(timeout=2)
            if any(thread.is_alive() for thread in self.threads):
                raise RuntimeError('output streams did not close')
        except Exception as exc:
            raise BrowserCleanupError('Moli process cleanup unverified; private state preserved') from exc

    def wait(self, timeout):
        deadline = time.monotonic() + timeout
        while self.process.poll() is None:
            if self.overflow:
                raise BrowserError('Moli output exceeded its bound')
            if time.monotonic() >= deadline:
                raise BrowserError('Moli execution timed out')
            time.sleep(0.02)
        code = self.process.wait(timeout=1)
        for thread in self.threads:
            thread.join(timeout=1)
        if code != 0 or self.overflow or self.process.background_processes_started:
            raise BrowserError(f'Moli execution failed (exit={code}, output_overflow={self.overflow})')
        return bytes(self.output[0])


def _budget(timeout_seconds):
    if not 1 <= timeout_seconds <= 300:
        raise BrowserError('timeout_seconds must be between 1 and 300')


def fetch_page(install_root, workspace_root, url, *, allow_private_networks=False,
               timeout_seconds=30, dump='markdown', layout=False):
    """Fetch an HTTP(S) document with JavaScript and an ephemeral profile."""
    _budget(timeout_seconds)
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
        raise BrowserError('fetch requires an HTTP(S) URL without embedded credentials')
    if dump not in {'markdown', 'html', 'json', 'semantic_tree_text'}:
        raise BrowserError('unsupported text output format')
    runtime = resolve(install_root)
    with _private_state(workspace_root) as (state, env):
        argv = [runtime['executable'], 'fetch', '--fail', '--dump', dump, '--wait', 'done',
                '--timeout', str(timeout_seconds * 1000), '--profile-dir', '../profile']
        if not allow_private_networks:
            argv.append('--block-private-networks')
        if layout:
            argv.append('--layout')
        argv.append(url)
        child = _Process(state.command(argv[0], argv[1:], 'browser'), None, env)
        try:
            output = child.wait(timeout_seconds).decode('utf-8', errors='strict')
            if not output.strip():
                raise BrowserError('Moli returned empty page content')
        finally:
            child.close()
    return {'status': 'pass', 'provider': 'moli', 'version': runtime['active_version'],
            'content': output, 'cleanup': 'complete', 'evidence_kind': 'browser-page-content'}


@contextmanager
def browser_session(install_root, workspace_root, *, layout=False,
                    allow_private_networks=False, timeout_seconds=30):
    """Yield a live CDP endpoint; close clients inside this context before it exits."""
    _budget(timeout_seconds)
    runtime = resolve(install_root)
    with _private_state(workspace_root) as (state, env):
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        endpoint = f'http://127.0.0.1:{port}'
        argv = [runtime['executable'], 'serve', '--host', '127.0.0.1', '--port', str(port),
                '--profile-dir', '../profile']
        if layout:
            argv.append('--layout')
        if not allow_private_networks:
            argv.append('--block-private-networks')
        child = _Process(state.command(argv[0], argv[1:], 'browser'), None, env)
        try:
            deadline = time.monotonic() + timeout_seconds
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            while True:
                if child.process.poll() is not None or child.overflow:
                    raise BrowserError('Moli CDP server failed before readiness')
                try:
                    with opener.open(endpoint + '/json/version', timeout=0.5) as response:
                        data = response.read(65537)
                    if len(data) > 65536:
                        raise BrowserError('Moli CDP discovery exceeds its bound')
                    version = json.loads(data)
                    websocket = urllib.parse.urlsplit(str(version.get('webSocketDebuggerUrl', '')))
                    if websocket.scheme not in {'ws', 'wss'} or websocket.hostname != '127.0.0.1' or websocket.port != port:
                        raise BrowserError('Moli CDP discovery returned an unexpected endpoint')
                    break
                except (OSError, json.JSONDecodeError):
                    if time.monotonic() >= deadline:
                        raise BrowserError('Moli CDP readiness timed out') from None
                    time.sleep(0.05)
            yield {'provider': 'moli', 'endpoint': endpoint, 'version': runtime['active_version'],
                   'pid': child.process.pid, 'layout': layout}
        finally:
            child.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install-root', required=True)
    parser.add_argument('--workspace-root', required=True)
    parser.add_argument('--allow-private-networks', action='store_true', help='only for an authorized local/intranet task')
    parser.add_argument('--timeout-seconds', type=int, default=30)
    parser.add_argument('url')
    args = parser.parse_args()
    try:
        result = fetch_page(args.install_root, args.workspace_root, args.url,
                            allow_private_networks=args.allow_private_networks, timeout_seconds=args.timeout_seconds)
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({'status': 'unavailable', 'provider': 'moli', 'detail': str(exc),
                          'fallback': 'authorized-host-browser'}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
