"""v0.5.0 蓝图与独立验证门测试：纯函数单测 + 真实 Lean 4 集成测试（未安装 Lean 时自动跳过）。"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from leanpilot.lean_lsp import find_lean_tool
from leanpilot.tools import ToolContext, default_tools, execute
from leanpilot.tools.blueprint import split_deps, topo_order
from leanpilot.tools.verify import (
    find_axiom_decls,
    find_sorry_lines,
    normalize_statement,
    parse_axioms_output,
    strip_lean_comments,
)

TOOLS = default_tools()
HAVE_LEAN = find_lean_tool("lean") is not None


def _bp(ctx, **kwargs):
    return execute(TOOLS, "blueprint", kwargs, ctx)


class TestBlueprintPure(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.ctx = ToolContext(cwd=self.root)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_split_and_topo(self):
        self.assertEqual(split_deps("a, b；c  a"), ["a", "b", "c"])
        self.assertEqual(split_deps(["x", "y", "x"]), ["x", "y"])
        self.assertEqual(split_deps(None), [])
        data = {"nodes": [
            {"id": "a", "deps": []},
            {"id": "b", "deps": ["a"]},
            {"id": "c", "deps": ["a"]},
            {"id": "d", "deps": ["b", "c"]},
        ]}
        order = topo_order(data)
        self.assertEqual(order[0], "a")
        self.assertEqual(order[-1], "d")
        self.assertTrue(order.index("b") < order.index("d") and order.index("c") < order.index("d"))

    def test_init_existing_and_force(self):
        self.assertIn("已创建蓝图", _bp(self.ctx, action="init"))
        self.assertIn("已存在", _bp(self.ctx, action="init"))
        self.assertIn("已创建蓝图", _bp(self.ctx, action="init", force=True))

    def test_full_flow_bottom_up(self):
        self.assertIn("已创建蓝图", _bp(self.ctx, action="init"))
        out = _bp(self.ctx, action="add", id="a", statement="(n : Nat) : n + 0 = n",
                  lean_name="Demo.a", file="Demo.lean")
        self.assertIn("已添加节点 a", out)
        self.assertIn("当前可执行", out)
        out = _bp(self.ctx, action="add", id="b", statement="(n : Nat) : n * 1 = n",
                  lean_name="Demo.b", file="Demo.lean", deps="a")
        self.assertIn("进度 0/2", out)

        out = _bp(self.ctx, action="next")
        self.assertIn("- a（theorem）", out)
        self.assertNotIn("- b（theorem）", out)

        # 状态为 pending 时 b 被阻塞
        out = _bp(self.ctx, action="status")
        self.assertIn("可执行（1", out)
        self.assertIn("- b ← 待 a", out)

        out = _bp(self.ctx, action="update", id="a", status="proved")
        self.assertIn("pending → proved", out)
        self.assertIn("进度 1/2", out)

        # 断点续传：重启上下文后仍读同一蓝图
        ctx2 = ToolContext(cwd=self.root)
        out = _bp(ctx2, action="next")
        self.assertIn("- b（theorem）", out)
        self.assertNotIn("- a（theorem）", out)

        out = _bp(ctx2, action="update", id="b", status="proved")
        self.assertIn("进度 2/2", out)
        out = _bp(ctx2, action="next")
        self.assertIn("全部完成", out)

        out = _bp(ctx2, action="show", id="a")
        self.assertIn("Lean 声明：Demo.a @ Demo.lean", out)
        out = _bp(ctx2, action="graph")
        self.assertIn("1. a [proved]", out)
        self.assertIn("2. b [proved] ← 依赖 a", out)

        saved = json.loads((self.root / "leanpilot_blueprint.json").read_text(encoding="utf-8"))
        self.assertEqual([n["id"] for n in saved["nodes"]], ["a", "b"])

    def test_update_fields_and_cycle_rejected(self):
        _bp(self.ctx, action="init")
        _bp(self.ctx, action="add", id="c", statement="True")
        _bp(self.ctx, action="add", id="d", statement="True", deps="c")
        out = _bp(self.ctx, action="update", id="c", deps="d")
        self.assertIn("环", out)
        # 落盘的依赖未被污染
        saved = json.loads((self.root / "leanpilot_blueprint.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["nodes"][0]["deps"], [])

        out = _bp(self.ctx, action="update", id="d", status="failed", notes="omega 不适用")
        self.assertIn("failed", out)
        out = _bp(self.ctx, action="status")
        self.assertIn("需处理（1）", out)
        self.assertIn("omega 不适用", out)
        out = _bp(self.ctx, action="next")
        # d 失败后，c 仍可执行
        self.assertIn("- c（theorem）", out)

    def test_errors(self):
        self.assertIn("蓝图不存在", _bp(self.ctx, action="status"))
        _bp(self.ctx, action="init")
        self.assertIn("需要 id", _bp(self.ctx, action="add"))
        self.assertIn("依赖节点不存在", _bp(self.ctx, action="add", id="x", deps="nodep"))
        self.assertIn("不能依赖自身", _bp(self.ctx, action="add", id="x", deps="x"))
        _bp(self.ctx, action="add", id="x")
        self.assertIn("已存在", _bp(self.ctx, action="add", id="x"))
        self.assertIn("status 非法", _bp(self.ctx, action="update", id="x", status="done"))
        self.assertIn("节点不存在", _bp(self.ctx, action="update", id="zz"))
        self.assertIn("未知 action", _bp(self.ctx, action="nope"))
        self.assertIn("kind 非法", _bp(self.ctx, action="add", id="y", kind="axiom"))
        self.assertIn("需要 id", _bp(self.ctx, action="show"))

    def test_readonly_action_skips_confirm(self):
        asked = []
        ctx = ToolContext(cwd=self.root, confirm=lambda name, summary: asked.append(name) or False)
        _bp(ctx, action="init")  # 蓝图是系统记录文件，不走变更确认闸门
        _bp(ctx, action="status")
        self.assertEqual(asked, [])


class TestVerifyPure(unittest.TestCase):
    def test_strip_comments_keeps_lines_and_strings(self):
        src = (
            '-- sorry in line comment\n'
            'theorem a : True := by\n'
            '  /- block sorry\n'
            '     /- nested sorry -/ still sorry -/\n'
            '  have s : String := "a -- b sorry"\n'
            '  exact sorry\n'
        )
        code = strip_lean_comments(src)
        self.assertEqual(len(code.splitlines()), len(src.splitlines()))
        self.assertRegex(code, r'"\s+"')  # 字符串内容被清空，其中的 -- 与 sorry 不参与扫描
        self.assertNotIn("sorry", code.splitlines()[4])
        self.assertNotIn("a -- b", code)
        self.assertEqual(find_sorry_lines(code), [6])
        self.assertEqual(find_sorry_lines(strip_lean_comments("theorem t : True := by exact trivial -- sorry\n")), [])

    def test_find_axiom_decls(self):
        src = (
            "axiom myAx : True\n"
            "-- axiom commented : True\n"
            "private axiom privAx : False\n"
            "#print axioms myAx\n"
            "theorem t : True := by trivial\n"
        )
        self.assertEqual(find_axiom_decls(strip_lean_comments(src)), [(1, "myAx"), (3, "privAx")])

    def test_parse_axioms_output(self):
        out = (
            "a.lean:1:49: error: dummy\n"
            "'t_good' does not depend on any axioms\n"
            "'t_sorry' depends on axioms: [sorryAx]\n"
            "'t_ax' depends on axioms: [propext, Classical.choice, Custom.ax]\n"
        )
        got = parse_axioms_output(out)
        self.assertEqual(got["t_good"], [])
        self.assertEqual(got["t_sorry"], ["sorryAx"])
        self.assertEqual(got["t_ax"], ["propext", "Classical.choice", "Custom.ax"])

    def test_normalize(self):
        self.assertEqual(normalize_statement("(n : Nat) :  n +\n 0 = n"), "(n : Nat) : n + 0 = n")
        self.assertNotEqual(normalize_statement("(n : Nat) : n + 0 = n"), normalize_statement("(n : Nat) : n = n + 0"))

    def test_tool_input_errors(self):
        with tempfile.TemporaryDirectory() as d:
            ctx = ToolContext(cwd=Path(d))
            self.assertIn("文件不存在", execute(TOOLS, "lean_verify", {"path": "none.lean"}, ctx))
            Path(d, "a.txt").write_text("x", encoding="utf-8")
            self.assertIn("只接受 .lean", execute(TOOLS, "lean_verify", {"path": "a.txt"}, ctx))
            self.assertIn("需要 path", execute(TOOLS, "lean_verify", {}, ctx))
            # 蓝图存在但无 proved 节点 → 拒绝工程级验收
            execute(TOOLS, "blueprint", {"action": "init"}, ctx)
            execute(TOOLS, "blueprint", {"action": "add", "id": "p", "statement": "True",
                                         "lean_name": "p", "file": "A.lean"}, ctx)
            self.assertIn("尚无 proved 节点",
                          execute(TOOLS, "lean_verify", {"blueprint": "leanpilot_blueprint.json"}, ctx))


GOOD = """namespace Demo

theorem add_zero (n : Nat) : n + 0 = n := by
  rfl

theorem mul_one (n : Nat) : n * 1 = n := by
  simp

end Demo
"""

PARTIAL = """namespace Demo

theorem add_zero (n : Nat) : n + 0 = n := by
  rfl

theorem mul_one (n : Nat) : n * 1 = n := by
  sorry

end Demo
"""

WITH_AXIOM = """axiom cheatAx : True

theorem t : True := cheatAx
"""


@unittest.skipUnless(HAVE_LEAN, "未安装 Lean 4 工具链（lean / lake），跳过集成测试")
class TestVerifyWithLean(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp())
        cls.ctx = ToolContext(cwd=cls.root)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def _write(self, name, content):
        (self.root / name).write_text(content, encoding="utf-8")

    def _blueprint(self):
        execute(TOOLS, "blueprint", {"action": "init"}, self.ctx)
        execute(TOOLS, "blueprint", {"action": "add", "id": "add_zero",
                                     "statement": "(n : Nat) : n + 0 = n",
                                     "lean_name": "Demo.add_zero", "file": "Good.lean"}, self.ctx)
        execute(TOOLS, "blueprint", {"action": "add", "id": "mul_one",
                                     "statement": "(n : Nat) : n * 1 = n",
                                     "lean_name": "Demo.mul_one", "file": "Good.lean",
                                     "deps": "add_zero"}, self.ctx)

    def test_full_file_pass_without_blueprint(self):
        self._write("Good.lean", GOOD)
        out = execute(TOOLS, "lean_verify", {"path": "Good.lean"}, self.ctx)
        self.assertIn("lean_verify Good.lean：通过", out)
        self.assertIn("公理合规 2/2", out)
        self.assertIn("结论：通过", out)
        # 临时副本已清理
        self.assertEqual(list(self.root.glob("__leanpilot_verify_*")), [])

    def test_partial_file_target_scope(self):
        self._write("Good.lean", PARTIAL)
        # 整文件验收：剩余 sorry 直接不通过
        out = execute(TOOLS, "lean_verify", {"path": "Good.lean"}, self.ctx)
        self.assertIn("：失败", out)
        self.assertIn("存在 sorry", out)
        self.assertIn("目标定理含 sorry：Demo.mul_one", out)
        # 仅验收 add_zero：通过（mul_one 的 sorry 不计入）
        out = execute(TOOLS, "lean_verify", {"path": "Good.lean", "names": "Demo.add_zero"}, self.ctx)
        self.assertIn("：通过", out)
        self.assertIn("文件内残留 sorry 行", out)  # 仍如实列出文件残留
        # 仅验收 mul_one：目标本身依赖 sorryAx，不通过
        out = execute(TOOLS, "lean_verify", {"path": "Good.lean", "names": "Demo.mul_one"}, self.ctx)
        self.assertIn("：失败", out)
        self.assertIn("目标定理含 sorry：Demo.mul_one", out)

    def test_custom_axiom_rejected(self):
        self._write("Ax.lean", WITH_AXIOM)
        out = execute(TOOLS, "lean_verify", {"path": "Ax.lean"}, self.ctx)
        self.assertIn("：失败", out)
        self.assertIn("自定义 axiom", out)
        self.assertIn("cheatAx", out)
        self.assertIn("非标准公理：cheatAx", out)

    def test_compile_error_rejected(self):
        bad = "theorem broken (n : Nat) : n = 0 := by\n  omega\n"
        self._write("Bad.lean", bad)
        out = execute(TOOLS, "lean_verify", {"path": "Bad.lean"}, self.ctx)
        self.assertIn("：失败", out)
        self.assertIn("编译错误", out)

    def test_statement_compare_with_blueprint(self):
        self._write("Good.lean", GOOD)
        self._blueprint()
        out = execute(TOOLS, "lean_verify",
                      {"path": "Good.lean", "names": "Demo.add_zero Demo.mul_one", "blueprint": "leanpilot_blueprint.json"},
                      self.ctx)
        self.assertIn("：通过", out)
        self.assertIn("陈述一致 2/2", out)
        self.assertIn("Demo.mul_one：一致", out)

        # 篡改蓝图陈述（换序）→ 逐字比对不通过
        execute(TOOLS, "blueprint",
                {"action": "update", "id": "mul_one", "statement": "(n : Nat) : n * 1 ≡ 1 * n"}, self.ctx)
        out = execute(TOOLS, "lean_verify",
                      {"path": "Good.lean", "names": "Demo.mul_one", "blueprint": "leanpilot_blueprint.json"},
                      self.ctx)
        self.assertIn("：失败", out)
        self.assertIn("陈述不一致 1 处", out)
        self.assertIn("Demo.mul_one：不一致", out)
        self.assertIn("蓝图：", out)
        self.assertIn("源码：", out)


    def test_project_verify_via_blueprint(self):
        self._write("Good.lean", GOOD)
        self._write("Extra.lean", "theorem extra_triv : True := trivial\n")
        bp = "bp_project.json"
        execute(TOOLS, "blueprint", {"action": "init", "path": bp}, self.ctx)
        execute(TOOLS, "blueprint", {"action": "add", "path": bp, "id": "add_zero",
                                     "statement": "(n : Nat) : n + 0 = n",
                                     "lean_name": "Demo.add_zero", "file": "Good.lean"}, self.ctx)
        execute(TOOLS, "blueprint", {"action": "add", "path": bp, "id": "mul_one",
                                     "statement": "(n : Nat) : n * 1 = n",
                                     "lean_name": "Demo.mul_one", "file": "Good.lean",
                                     "deps": "add_zero"}, self.ctx)
        execute(TOOLS, "blueprint", {"action": "add", "path": bp, "id": "extra_triv",
                                     "statement": ": True", "lean_name": "extra_triv",
                                     "file": "Extra.lean"}, self.ctx)
        for nid in ("add_zero", "mul_one", "extra_triv"):
            execute(TOOLS, "blueprint", {"action": "update", "path": bp, "id": nid, "status": "proved"}, self.ctx)

        out = execute(TOOLS, "lean_verify", {"blueprint": bp}, self.ctx)
        self.assertIn("lean_verify 工程（蓝图 bp_project.json）：通过", out)
        self.assertIn("通过文件 2/2", out)
        self.assertIn("- Good.lean：通过", out)
        self.assertIn("- Extra.lean：通过", out)

        # 破坏 Extra.lean → 工程级验收失败并列出失败文件详细
        self._write("Extra.lean", "theorem extra_triv : True := by\n  sorry\n")
        try:
            out = execute(TOOLS, "lean_verify", {"blueprint": bp}, self.ctx)
            self.assertIn("lean_verify 工程（蓝图 bp_project.json）：失败", out)
            self.assertIn("通过文件 1/2", out)
            self.assertIn("- Extra.lean：失败", out)
            self.assertIn("--- Extra.lean 详细 ---", out)
            self.assertIn("工程级验收不通过", out)
        finally:
            self._write("Extra.lean", "theorem extra_triv : True := trivial\n")

        # pending 节点不计入工程级验收
        execute(TOOLS, "blueprint", {"action": "add", "path": bp, "id": "todo",
                                     "statement": ": True", "lean_name": "todo",
                                     "file": "Todo.lean"}, self.ctx)
        out = execute(TOOLS, "lean_verify", {"blueprint": bp}, self.ctx)
        self.assertIn("：通过", out.splitlines()[0])
        self.assertIn("proved 节点 3 个", out)


if __name__ == "__main__":
    unittest.main()
