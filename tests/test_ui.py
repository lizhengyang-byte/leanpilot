"""终端界面（ui）测试：配色开关、工具摘要、结果图标判定、思考动画、确认询问、横幅。"""

import io
import time
import unittest
from unittest import mock

from leanpilot import ui


class TestUIPure(unittest.TestCase):
    def setUp(self):
        self._color, self._unicode = ui._COLOR, ui._UNICODE
        ui._COLOR, ui._UNICODE = False, True

    def tearDown(self):
        ui._COLOR, ui._UNICODE = self._color, self._unicode

    def test_summarize_tool_all(self):
        self.assertEqual(ui.summarize_tool("read", {"path": "a.lean"}), "a.lean")
        self.assertIn("3 字符", ui.summarize_tool("write", {"path": "a.txt", "content": "abc"}))
        self.assertIn("echo hi", ui.summarize_tool("bash", {"command": "echo hi"}))
        self.assertEqual(ui.summarize_tool("lean_verify", {"blueprint": "bp.json"}), "bp.json")
        self.assertIn("Demo.add_zero", ui.summarize_tool("lean_verify", {"path": "a.lean", "names": "Demo.add_zero"}))
        self.assertIn("next", ui.summarize_tool("blueprint", {"action": "next"}))
        self.assertIn("unknown", ui.summarize_tool("mystery", {"x": "unknown"}))

    def test_color_switches(self):
        ui._COLOR = True
        self.assertIn("\033[", ui.cyan("x"))
        self.assertIn("\033[", ui.bold("x"))
        self.assertIn("\033[", ui.green("x"))
        self.assertIn("\033[", ui.red("x"))
        self.assertIn("\033[", ui.violet("x"))
        ui._COLOR = False
        self.assertEqual(ui.cyan("x"), "x")
        self.assertEqual(ui.red("x"), "x")

    def test_banner_plain_text(self):
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            ui.banner("9.9.9", "mock-model", "/tmp/proj", provider="openai",
                      base_url="http://127.0.0.1:9/v1", key_masked="sk-***test", tools=16)
        out = buf.getvalue()
        for needle in ("LeanPilot", "9.9.9", "mock-model", "openai", "/tmp/proj", "16 个工具就绪", "sk-***test"):
            self.assertIn(needle, out)

    def test_tool_result_verdict_icons(self):
        ui._UNICODE = True
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            ui.print_tool_result("exit_code: 0\nok")
            ui.print_tool_result("错误：文件不存在：/x.lean")
            ui.print_tool_result("lean_verify 工程（蓝图 bp.json）：通过（文件 1 个）")
            ui.print_tool_result("lean_verify 工程（蓝图 bp.json）：失败（通过文件 0/1）")
            ui.print_tool_result("1\timport Mathlib")
        out = buf.getvalue()
        self.assertIn("✓", out)
        self.assertIn("✗", out)
        self.assertIn("⎿", out)
        self.assertEqual(ui._verdict("exit_code: 0\nok"), "good")
        self.assertEqual(ui._verdict("exit_code: 1\nboom"), "bad")
        self.assertEqual(ui._verdict("错误：x"), "bad")
        self.assertEqual(ui._verdict("lean_verify Good.lean：通过（目标定理 1 个）"), "good")
        self.assertEqual(ui._verdict("lean_verify Good.lean：失败（存在 sorry）"), "bad")
        self.assertEqual(ui._verdict("1\timport Mathlib"), "neutral")

    def test_tool_result_truncates_long_output(self):
        ui._UNICODE = True
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            ui.print_tool_result("\n".join(f"line {i}" for i in range(40)))
        out = buf.getvalue()
        self.assertIn("共 40 行", out)

    def test_ascii_fallback(self):
        ui._UNICODE = False
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            ui.banner("1.0", "m", ".")
            ui.print_tool_call("read", {"path": "a"})
        out = buf.getvalue()
        self.assertNotIn("●", out)
        self.assertIn("read", out)


class TestSpinner(unittest.TestCase):
    def test_disabled_silent(self):
        buf = io.StringIO()
        sp = ui.Spinner("思考中", stream=buf, enabled=False, interval=0.01)
        sp.start()
        sp.stop()
        self.assertEqual(buf.getvalue(), "")

    def test_enabled_renders_and_clears(self):
        buf = io.StringIO()
        sp = ui.Spinner("思考中", stream=buf, enabled=True, interval=0.01)
        sp.start()
        time.sleep(0.15)
        sp.stop()
        out = buf.getvalue()
        self.assertIn("思考中", out)
        self.assertIn("\r", out)
        self.assertTrue(out.endswith("\r"))  # 退出时清掉动画行

    def test_stop_is_idempotent(self):
        sp = ui.Spinner("思考中", stream=io.StringIO(), enabled=False)
        sp.stop()
        sp.stop()
        sp.start()
        sp.stop()
        sp.stop()


class TestConfirm(unittest.TestCase):
    def test_enter_or_y_allows(self):
        with mock.patch("builtins.input", return_value=""):
            self.assertEqual(ui.ask_confirm("write", "a.txt"), "y")
        with mock.patch("builtins.input", return_value="y"):
            self.assertEqual(ui.ask_confirm("bash", "ls"), "y")
        with mock.patch("builtins.input", return_value="a"):
            self.assertEqual(ui.ask_confirm("bash", "ls"), "a")
        with mock.patch("builtins.input", return_value="n"):
            self.assertEqual(ui.ask_confirm("bash", "rm"), "n")
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertEqual(ui.ask_confirm("bash", "rm"), "n")


if __name__ == "__main__":
    unittest.main()
