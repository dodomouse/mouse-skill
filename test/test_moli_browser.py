"""Browser preference, bounded execution and real optional Moli lifecycle checks."""
import http.server
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


browser = load(ROOT / 'wuyong-task-wizard/internal-runtime/browser/moli_browser.py', '_browser_test')
route = load(ROOT / 'scripts/wuyong_route_engine.py', '_browser_route_test')


class BrowserRoutingTests(unittest.TestCase):
    def test_web_tasks_prefer_moli(self):
        for text in ('读取 https://example.com', '网页截图', '用 Playwright 检查页面', '启动 CDP server', '不用宿主浏览器，用 Moli 读取网页', '不用 Chrome，用 Moli 读取网页'):
            with self.subTest(text=text):
                plan = route._browser_plan(text, None)
                self.assertEqual(plan['status'], 'requested')
                self.assertEqual(plan['preferred_provider'], 'moli')
                self.assertEqual(plan['runtime_install'], 'forbidden')

    def test_explicit_browser_and_existing_login_win(self):
        for text in ('使用 Chrome 打开网页', 'using Safari browser', '读取已登录浏览器的当前标签', '不要 moli，用 Chrome 打开网页', '禁用 moli，读取网页'):
            self.assertEqual(route._browser_plan(text, None)['status'], 'host-browser-requested')

    def test_unrelated_negative_and_policy_blocked(self):
        for text in ('修复本地排序函数', '不要浏览器，读本地文件', 'do not use browser'):
            self.assertEqual(route._browser_plan(text, None)['status'], 'not-required')
        self.assertEqual(route._browser_plan('browser screenshot', None, permitted=False)['status'], 'blocked')

    def test_public_route_emits_plan(self):
        result = route.decide_route(user_text='用浏览器读取 https://example.com')
        self.assertEqual(result['browser_plan']['status'], 'requested')
        self.assertEqual(result['browser_plan']['preferred_provider'], 'moli')



class BrowserBoundaryTests(unittest.TestCase):
    def test_rejects_credentials_non_http_and_unbounded_parameters(self):
        for url in ('file:///etc/passwd', 'https://user:secret@example.com', 'javascript:alert(1)'):
            with self.assertRaises(browser.BrowserError):
                browser.fetch_page('.', '.', url)
        with self.assertRaises(browser.BrowserError):
            browser.fetch_page('.', '.', 'https://example.com', timeout_seconds=1000)

    def test_unavailable_never_installs(self):
        with mock.patch.object(browser, 'resolve', side_effect=browser.BrowserError('missing')):
            with self.assertRaisesRegex(browser.BrowserError, 'missing'):
                browser.fetch_page('.', '.', 'https://example.com')

    def test_state_is_private_and_removed(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'codex_artifact') as directory:
            with mock.patch.dict(os.environ, {'SECRET_TOKEN': 'never-in-child'}):
                with browser._private_state(directory) as (state, env):
                    self.assertNotIn('SECRET_TOKEN', env)
                    self.assertTrue(state.path.is_relative_to(Path(directory)))
                    self.assertEqual(env['HOME'], '../home')
                self.assertFalse(state.path.exists())

    def test_cleanup_failure_preserves_state(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'codex_artifact') as directory:
            with self.assertRaises(browser.BrowserCleanupError):
                with browser._private_state(directory) as (state, env):
                    raise browser.BrowserCleanupError('process still alive')
            self.assertTrue(state.path.exists())

    def test_symlink_artifact_root_rejected(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'codex_artifact') as directory:
            workspace = Path(directory)
            outside = workspace / 'outside'
            outside.mkdir()
            try:
                (workspace / 'codex_artifact').symlink_to(outside, target_is_directory=True)
            except OSError:
                self.skipTest('symlinks unavailable')
            with self.assertRaises((RuntimeError, OSError)):
                with browser._private_state(workspace):
                    self.fail('symlink must not be followed')


@unittest.skipUnless(os.environ.get('MOLI_TEST_BINARY'), 'set MOLI_TEST_BINARY for real native browser checks')
class RealMoliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'codex_artifact')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        runtime = {'executable': os.environ['MOLI_TEST_BINARY'], 'active_version': '1.1.23'}
        patcher = mock.patch.object(browser, 'resolve', return_value=runtime)
        patcher.start()
        self.addCleanup(patcher.stop)
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(404 if self.path == '/missing' else 200)
                self.send_header('Content-Type', 'text/html')
                self.end_headers()
                self.wfile.write(b'<html><body><main id="result">loading</main><script>document.querySelector("main").textContent="moli-js-ready";</script></body></html>')
            def log_message(self, *_):
                pass
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)

    def test_real_javascript_fetch_and_cleanup(self):
        result = browser.fetch_page('.', self.root, self.url, allow_private_networks=True)
        self.assertIn('moli-js-ready', result['content'])
        self.assertEqual(result['cleanup'], 'complete')
        self.assertEqual(list((self.root / 'codex_artifact').iterdir()), [])

    def test_http_failure_and_private_network_block(self):
        for url, allow in ((self.url + '/missing', True), (self.url, False)):
            with self.assertRaises(browser.BrowserError):
                browser.fetch_page('.', self.root, url, allow_private_networks=allow)
        self.assertEqual(list((self.root / 'codex_artifact').iterdir()), [])

    @unittest.skipUnless(__import__('shutil').which('node'), 'Node required for native WebSocket CDP client')
    def test_cdp_navigates_and_evaluates_javascript(self):
        import subprocess
        client = r"""
const endpoint = process.argv[1], url = process.argv[2];
const meta = await (await fetch(endpoint + '/json/version')).json();
const ws = new WebSocket(meta.webSocketDebuggerUrl);
await new Promise((ok, fail) => {ws.onopen=ok;ws.onerror=fail;});
let id=0; const pending=new Map();
ws.onmessage = event => { const msg=JSON.parse(event.data); if(pending.has(msg.id)){const [ok,fail]=pending.get(msg.id);pending.delete(msg.id);msg.error ? fail(new Error(JSON.stringify(msg.error))) : ok(msg.result);} };
function send(method,params={},sessionId){return new Promise((ok,fail)=>{const n=++id;pending.set(n,[ok,fail]);ws.send(JSON.stringify({id:n,method,params,...(sessionId?{sessionId}: {})}));});}
try {
 const {targetId}=await send('Target.createTarget',{url:'about:blank'});
 const {sessionId}=await send('Target.attachToTarget',{targetId,flatten:true});
 await send('Page.enable',{},sessionId);
 await send('Page.navigate',{url},sessionId);
 let value='';
 for(let n=0;n<100;n++) { const result=await send('Runtime.evaluate',{expression:'document.body.innerText',returnByValue:true},sessionId);value=result.result?.value??'';if(value.includes('moli-js-ready')) break;await new Promise(r=>setTimeout(r,50)); }
 if(!value.includes('moli-js-ready')) throw new Error('CDP navigation did not execute page JavaScript');
 console.log('moli-cdp-js-ready');
} finally { ws.close(); }
"""
        with browser.browser_session('.', self.root, allow_private_networks=True) as session:
            result = subprocess.run(['node', '--input-type=module', '-e', client, session['endpoint'], self.url],
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('moli-cdp-js-ready', result.stdout)

    def test_cdp_endpoint_is_owned_and_closed_on_exception(self):
        with self.assertRaisesRegex(RuntimeError, 'caller failed'):
            with browser.browser_session('.', self.root, allow_private_networks=True) as session:
                port = int(session['endpoint'].rsplit(':', 1)[1])
                raise RuntimeError('caller failed')
        with socket.socket() as probe:
            self.assertNotEqual(probe.connect_ex(('127.0.0.1', port)), 0)
        self.assertEqual(list((self.root / 'codex_artifact').iterdir()), [])


if __name__ == '__main__':
    unittest.main()
