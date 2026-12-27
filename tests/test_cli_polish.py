"""命令行人性化打磨测试：配置向导、续行拼接、失败提示。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from leanpilot import cli

ROOT = Path(__file__).resolve().parents[1]


class TestJoinContinuation(unittest.TestCase):
    def test_plain_line_untouched(self):
        self.assertEqual(cli.join_continuation("读 Proofs.lean", lambda: None), "读 Proofs.lean")

    def test_backslash_joins_next_line(self):
        lines = iter(["读 Proofs.lean， \\", "补上 sorry"])
        out = cli.join_continuation("先读一下文件 \\", lambda: next(lines))
        self.assertEqual(out, "先读一下文件\n读 Proofs.lean，\n补上 sorry")

    def test_reader_none_stops(self):
        out = cli.join_continuation("只有半句 \\", lambda: None)
        self.assertEqual(out, "只有半句")

    def test_blank_lines_dropped(self):
        out = cli.join_continuation("a \\", lambda: "")
        self.assertEqual(out, "a")


class TestSetupWizard(unittest.TestCase):
    def test_run_setup_writes_config(self):
        with tempfile.TemporaryDirectory() as d:
            cfg_path = Path(d) / ".leanpilot" / "config.json"
            answers = iter(["deepseek", "openai", "https://api.deepseek.com/v1", "deepseek-chat"])
            with mock.patch("leanpilot.config.CONFIG_PATH", cfg_path):
                rc = cli.run_setup(input_fn=lambda _p="": next(answers), secret_fn=lambda _p="": "sk-test-1234567890")
            self.assertEqual(rc, 0)
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(data["provider"], "openai")
            self.assertEqual(data["model"], "deepseek-chat")
            self.assertEqual(data["base_url"], "https://api.deepseek.com/v1")
            self.assertEqual(data["api_key"], "sk-test-1234567890")
            self.assertEqual(data["max_steps"], 30)
            if os.name == "posix":
                self.assertEqual(cfg_path.stat().st_mode & 0o777, 0o600)

    def test_bad_provider_rejected(self):
        answers = iter(["deepseek", "grpc"])
        with tempfile.TemporaryDirectory() as d:
            cfg_path = Path(d) / "config.json"
            with mock.patch("leanpilot.config.CONFIG_PATH", cfg_path):
                rc = cli.run_setup(input_fn=lambda _p="": next(answers), secret_fn=lambda _p="": "sk-x")
            self.assertEqual(rc, 2)
            self.assertFalse(cfg_path.exists())

    def test_empty_key_rejected(self):
        answers = iter(["deepseek", "openai", "", ""])
        with tempfile.TemporaryDirectory() as d:
            cfg_path = Path(d) / "config.json"
            with mock.patch("leanpilot.config.CONFIG_PATH", cfg_path):
                rc = cli.run_setup(input_fn=lambda _p="": next(answers), secret_fn=lambda _p="": "")
            self.assertEqual(rc, 2)
            self.assertFalse(cfg_path.exists())


class TestCLISubprocess(unittest.TestCase):
    def _env(self, home: str) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
        env.update({"HOME": home, "NO_COLOR": "1", "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(ROOT)})
        return env

    def test_setup_via_stdin(self):
        with tempfile.TemporaryDirectory() as home:
            proc = subprocess.run(
                [sys.executable, "-m", "leanpilot", "--setup"],
                cwd=str(ROOT), env=self._env(home), capture_output=True, text=True, encoding="utf-8", timeout=60,
                input="deepseek\nopenai\nhttps://api.deepseek.com/v1\ndeepseek-flash\nsk-test-abcdef123456\n",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("配置已保存", proc.stdout)
            cfg = Path(home) / ".leanpilot" / "config.json"
            data = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertEqual(data["model"], "deepseek-flash")
            self.assertEqual(data["base_url"], "https://api.deepseek.com/v1")

    def test_llm_failure_has_setup_hint(self):
        with tempfile.TemporaryDirectory() as home:
            proc = subprocess.run(
                [sys.executable, "-m", "leanpilot", "-p", "x", "--api-key", "sk-test",
                 "--base-url", "http://127.0.0.1:9/v1", "--model", "m"],
                cwd=str(ROOT), env=self._env(home), capture_output=True, text=True, encoding="utf-8", timeout=60,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("模型调用失败", proc.stderr)
            self.assertIn("leanpilot --setup", proc.stderr)


if __name__ == "__main__":
    unittest.main()
