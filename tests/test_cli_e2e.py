"""端到端冒烟：本地起一个假的 OpenAI 兼容服务，子进程跑 `python -m leanpilot -p ...`。"""

import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class _Handler(BaseHTTPRequestHandler):
    calls: list = []
    auth_headers: list = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).calls.append(body)
        type(self).auth_headers.append(self.headers.get("Authorization"))
        n = len(type(self).calls)
        if n == 1:
            msg = {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "bash", "arguments": json.dumps({"command": "echo leanpilot-ok"})},
                    }
                ],
            }
        else:
            msg = {"role": "assistant", "content": "任务完成：已执行 echo。"}
        data = json.dumps({"choices": [{"message": msg}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class TestCLIEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_one_shot_runs_tool_loop(self):
        _Handler.calls.clear()
        _Handler.auth_headers.clear()
        env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
        env.update({"NO_COLOR": "1", "PYTHONIOENCODING": "utf-8"})
        proc = subprocess.run(
            [
                sys.executable, "-m", "leanpilot",
                "-p", "执行一条命令",
                "--api-key", "sk-test-key",
                "--base-url", f"http://127.0.0.1:{self.port}/v1",
                "--model", "mock-model",
                "--provider", "openai",
            ],
            cwd=str(ROOT), env=env, capture_output=True, text=True, encoding="utf-8", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("任务完成", proc.stdout)
        self.assertIn("bash", proc.stdout)
        self.assertEqual(len(_Handler.calls), 2)
        self.assertEqual(_Handler.auth_headers[0], "Bearer sk-test-key")
        first = _Handler.calls[0]
        self.assertEqual(first["model"], "mock-model")
        self.assertEqual(first["messages"][0]["role"], "system")
        tool_names = {t["function"]["name"] for t in first["tools"]}
        self.assertEqual(
            tool_names,
            {
                "read", "write", "edit", "bash", "web_search", "web_fetch",
                "lean_build", "lean_check", "lean_diagnostics", "lean_goal", "lean_step", "lean_search",
                "paper_search", "paper_theorems",
                "blueprint", "lean_verify",
            },
        )
        # 第二次请求里应带上 bash 的执行结果
        second_msgs = _Handler.calls[1]["messages"]
        self.assertEqual(second_msgs[-1]["role"], "tool")
        self.assertIn("leanpilot-ok", second_msgs[-1]["content"])
        self.assertIn("exit_code: 0", second_msgs[-1]["content"])

    def test_version(self):
        from leanpilot import __version__

        proc = subprocess.run([sys.executable, "-m", "leanpilot", "--version"], cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        self.assertIn(f"leanpilot {__version__}", proc.stdout)

    def test_missing_key_exits_2(self):
        import tempfile

        env = {k: v for k, v in os.environ.items() if "API_KEY" not in k}
        with tempfile.TemporaryDirectory() as home:  # 临时 HOME，确保读不到用户配置文件
            env["HOME"] = home
            proc = subprocess.run(
                [sys.executable, "-m", "leanpilot", "-p", "x"],
                cwd=str(ROOT), env=env, capture_output=True, text=True,
            )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("未找到 API 密钥", proc.stderr)

    def test_interactive_status_shows_usage_and_blueprint(self):
        import tempfile

        env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
        env.update({"NO_COLOR": "1", "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(ROOT)})
        with tempfile.TemporaryDirectory() as d:
            env["HOME"] = d
            blueprint = {
                "version": 1, "project": "demo",
                "nodes": [{"id": "a", "status": "proved"}, {"id": "b", "status": "pending"}],
            }
            Path(d, "leanpilot_blueprint.json").write_text(json.dumps(blueprint), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "leanpilot", "--api-key", "sk-test",
                 "--base-url", "http://127.0.0.1:9/v1", "--model", "mock-model"],
                cwd=d, env=env, input="/status\n/exit\n", capture_output=True, text=True, encoding="utf-8", timeout=60,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("模型 mock-model", proc.stdout)
        self.assertIn("累计用量", proc.stdout)
        self.assertIn("蓝图 leanpilot_blueprint.json：进度 1/2", proc.stdout)


if __name__ == "__main__":
    unittest.main()
