import tempfile
import unittest
from pathlib import Path

from leanpilot.tools import ToolContext, default_tools, execute

TOOLS = default_tools()


def run(name, **args):
    with tempfile.TemporaryDirectory() as d:
        ctx = ToolContext(cwd=Path(d))
        return execute(TOOLS, name, args, ctx), Path(d)


class TestWriteRead(unittest.TestCase):
    def test_write_creates_nested_and_read_with_line_numbers(self):
        ctx = ToolContext(cwd=Path(tempfile.mkdtemp()))
        out = execute(TOOLS, "write", {"path": "a/b/demo.lean", "content": "theorem t : True := trivial\n"}, ctx)
        self.assertIn("新建文件", out)
        out = execute(TOOLS, "read", {"path": "a/b/demo.lean"}, ctx)
        self.assertIn("1\ttheorem t : True := trivial", out)
        self.assertIn("共 1 行", out)

    def test_read_offset_limit(self):
        ctx = ToolContext(cwd=Path(tempfile.mkdtemp()))
        execute(TOOLS, "write", {"path": "n.txt", "content": "\n".join(f"L{i}" for i in range(1, 11))}, ctx)
        out = execute(TOOLS, "read", {"path": "n.txt", "offset": 3, "limit": 2}, ctx)
        self.assertIn("3\tL3", out)
        self.assertIn("4\tL4", out)
        self.assertNotIn("5\tL5", out)
        self.assertIn("offset=5", out)

    def test_read_missing_and_directory(self):
        ctx = ToolContext(cwd=Path(tempfile.mkdtemp()))
        self.assertIn("文件不存在", execute(TOOLS, "read", {"path": "nope.txt"}, ctx))
        (ctx.cwd / "sub").mkdir()
        out = execute(TOOLS, "read", {"path": "."}, ctx)
        self.assertIn("[D] sub", out)

    def test_write_overwrites(self):
        ctx = ToolContext(cwd=Path(tempfile.mkdtemp()))
        execute(TOOLS, "write", {"path": "x.txt", "content": "old"}, ctx)
        out = execute(TOOLS, "write", {"path": "x.txt", "content": "new"}, ctx)
        self.assertIn("覆盖文件", out)
        self.assertEqual((ctx.cwd / "x.txt").read_text(encoding="utf-8"), "new")


class TestEdit(unittest.TestCase):
    def setUp(self):
        self.ctx = ToolContext(cwd=Path(tempfile.mkdtemp()))
        execute(TOOLS, "write", {"path": "f.lean", "content": "a\nb\nb\nc\n"}, self.ctx)

    def test_unique_replace(self):
        out = execute(TOOLS, "edit", {"path": "f.lean", "old_string": "a", "new_string": "A"}, self.ctx)
        self.assertIn("替换 1 处", out)
        self.assertEqual((self.ctx.cwd / "f.lean").read_text(encoding="utf-8"), "A\nb\nb\nc\n")

    def test_non_unique_rejected(self):
        out = execute(TOOLS, "edit", {"path": "f.lean", "old_string": "b", "new_string": "B"}, self.ctx)
        self.assertIn("不唯一", out)
        self.assertIn("replace_all", out)

    def test_replace_all(self):
        out = execute(
            TOOLS, "edit", {"path": "f.lean", "old_string": "b", "new_string": "B", "replace_all": True}, self.ctx
        )
        self.assertIn("替换 2 处", out)
        self.assertEqual((self.ctx.cwd / "f.lean").read_text(encoding="utf-8"), "a\nB\nB\nc\n")

    def test_not_found(self):
        out = execute(TOOLS, "edit", {"path": "f.lean", "old_string": "zzz", "new_string": "x"}, self.ctx)
        self.assertIn("未找到", out)


class TestRegistry(unittest.TestCase):
    def test_unknown_tool(self):
        out = execute(TOOLS, "hack", {}, ToolContext(cwd=Path(".")))
        self.assertIn("未知工具", out)

    def test_missing_required(self):
        out = execute(TOOLS, "read", {}, ToolContext(cwd=Path(".")))
        self.assertIn("缺少必填参数", out)

    def test_confirm_deny(self):
        ctx = ToolContext(cwd=Path(tempfile.mkdtemp()), confirm=lambda name, summary: False)
        out = execute(TOOLS, "write", {"path": "x.txt", "content": "1"}, ctx)
        self.assertIn("拒绝", out)
        self.assertFalse((ctx.cwd / "x.txt").exists())

    def test_confirm_allow(self):
        ctx = ToolContext(cwd=Path(tempfile.mkdtemp()), confirm=lambda name, summary: True)
        out = execute(TOOLS, "write", {"path": "y.txt", "content": "1"}, ctx)
        self.assertIn("已新建", out)


if __name__ == "__main__":
    unittest.main()