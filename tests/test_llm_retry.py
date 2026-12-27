"""LLM 接口瞬态错误重试测试：本地 HTTP 服务模拟 429 / 5xx 后恢复或持续失败。"""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from leanpilot import llm
from leanpilot.llm import AnthropicClient, LLMError, OpenAIClient

OK_OPENAI = {
    "choices": [{"message": {"role": "assistant", "content": "ok"}}],
    "usage": {"prompt_tokens": 3, "completion_tokens": 1},
}
OK_ANTHROPIC = {"content": [{"type": "text", "text": "ok"}], "usage": {"input_tokens": 2, "output_tokens": 1}}


class _Server:
    """按脚本依次返回 (status, headers, body)，脚本用完后重复最后一项。"""

    def __init__(self, script):
        self.script = list(script)
        self.hits = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                self.rfile.read(length)
                status, headers, body = outer.script[min(outer.hits, len(outer.script) - 1)]
                outer.hits += 1
                data = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class TestLLMRetry(unittest.TestCase):
    def setUp(self):
        self.sleeps = []
        self._orig_sleep = llm._sleep
        llm._sleep = lambda s: self.sleeps.append(s)

    def tearDown(self):
        llm._sleep = self._orig_sleep

    def _client(self, port, kind="openai"):
        if kind == "openai":
            return OpenAIClient(f"http://127.0.0.1:{port}/v1", "sk-test", "m")
        return AnthropicClient(f"http://127.0.0.1:{port}", "sk-test", "m")

    def test_openai_retries_429_and_503_then_succeeds(self):
        srv = _Server([
            (429, {"Retry-After": "2"}, {"error": "rate limited"}),
            (503, {}, {"error": "overloaded"}),
            (200, {}, OK_OPENAI),
        ])
        try:
            resp = self._client(srv.port).chat("sys", [{"role": "user", "content": "hi"}], [])
        finally:
            srv.close()
        self.assertEqual(resp["content"], "ok")
        self.assertEqual(srv.hits, 3)
        self.assertEqual(self.sleeps, [2.0, 2.0])  # 先按 Retry-After=2，再按指数退避 2^(2-1)

    def test_persistent_500_raises_after_three_attempts(self):
        srv = _Server([(500, {}, {"error": "boom"})])
        try:
            with self.assertRaises(LLMError) as ctx:
                self._client(srv.port).chat("sys", [{"role": "user", "content": "hi"}], [])
        finally:
            srv.close()
        self.assertEqual(srv.hits, 3)
        self.assertIn("HTTP 500", str(ctx.exception))
        self.assertEqual(len(self.sleeps), 2)

    def test_anthropic_retries_529(self):
        srv = _Server([(529, {}, {"type": "error"}), (200, {}, OK_ANTHROPIC)])
        try:
            resp = self._client(srv.port, "anthropic").chat("sys", [{"role": "user", "content": "hi"}], [])
        finally:
            srv.close()
        self.assertEqual(resp["content"], "ok")
        self.assertEqual(srv.hits, 2)

    def test_non_retryable_400_not_retried(self):
        srv = _Server([(400, {}, {"error": "bad request"})])
        try:
            with self.assertRaises(LLMError) as ctx:
                self._client(srv.port).chat("sys", [{"role": "user", "content": "hi"}], [])
        finally:
            srv.close()
        self.assertEqual(srv.hits, 1)
        self.assertEqual(self.sleeps, [])
        self.assertIn("HTTP 400", str(ctx.exception))

    def test_retry_wait_bounds(self):
        self.assertEqual(llm._retry_wait({"Retry-After": "999"}, 1), llm.RETRY_MAX_WAIT)
        self.assertEqual(llm._retry_wait({"Retry-After": "0"}, 1), 0.0)
        self.assertEqual(llm._retry_wait({"Retry-After": "abc"}, 3), 4.0)
        self.assertEqual(llm._retry_wait(None, 1), 1.0)
        self.assertEqual(llm._retry_wait({}, 2), 2.0)


if __name__ == "__main__":
    unittest.main()
