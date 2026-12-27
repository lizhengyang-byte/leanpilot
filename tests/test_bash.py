import tempfile
import unittest
from pathlib import Path

from leanpilot.tools import ToolContext, default_tools, execute

TOOLS = default_tools()


class TestBash(unittest.TestCase):
    def setUp(self):
        self.ctx = ToolContext(cwd=Path(tempfile.mkdtemp()))

    def test_echo_exit_zero(self):
        out = execute(TOOLS, "bash", {"command": "echo hello-leanpilot"}, self.ctx)
        self.assertIn("exit_code: 0", out)
        self.assertIn("hello-leanpilot", out)

    def test_nonzero_exit(self):
        out = execute(TOOLS, "bash", {"command": "echo oops >&2; exit 3"}, self.ctx)
        self.assertIn("exit_code: 3", out)
        self.assertIn("oops", out)

    def test_runs_in_cwd(self):
        (self.ctx.cwd / "marker.txt").write_text("x", encoding="utf-8")
        out = execute(TOOLS, "bash", {"command": "ls"}, self.ctx)
        self.assertIn("marker.txt", out)

    def test_timeout(self):
        out = execute(TOOLS, "bash", {"command": "sleep 5", "timeout": 1}, self.ctx)
        self.assertIn("超过 1s", out)

    def test_empty_command(self):
        out = execute(TOOLS, "bash", {"command": "   "}, self.ctx)
        self.assertIn("不能为空", out)

    def test_output_clipped(self):
        out = execute(TOOLS, "bash", {"command": "python3 -c \"print('x'*60000)\""}, self.ctx)
        self.assertIn("输出过长", out)
        self.assertLess(len(out), 25_000)


if __name__ == "__main__":
    unittest.main()