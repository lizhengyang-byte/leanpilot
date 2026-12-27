"""定理检索工具测试：本地声明解析、匹配排序、LeanSearch / Loogle 解析与格式化。"""

import os
import tempfile
import unittest
from pathlib import Path

from leanpilot.tools import ToolContext, default_tools, execute
from leanpilot.tools.lean_search import (
    _loogle,
    _leansearch,
    iter_declarations,
    lean_search,
    local_search,
    parse_leansearch,
    parse_loogle,
)

TOOLS = default_tools()

SAMPLE_LEAN = """/-- 加法零元 -/
theorem foo_bar (n : Nat) : n + 0 = n := by
  omega

@[simp] lemma baz_qux {α : Type} [AddCommMonoid α] (a b : α) :
    a + b = b + a := by
  ac_rfl

private def myHelper (x : Nat) : Nat := x + 1

instance instInhabitedNat : Inhabited Nat := ⟨0⟩
"""


class TestDeclarations(unittest.TestCase):
    def test_iter_declarations(self):
        decls = iter_declarations(SAMPLE_LEAN)
        names = [d["name"] for d in decls]
        self.assertEqual(names, ["foo_bar", "baz_qux", "myHelper", "instInhabitedNat"])
        kinds = [d["kind"] for d in decls]
        self.assertEqual(kinds, ["theorem", "lemma", "def", "instance"])
        self.assertEqual(decls[0]["line"], 2)
        self.assertIn("(n : Nat)", decls[0]["signature"])
        self.assertNotIn(":=", decls[0]["signature"])
        self.assertIn("(a b : α)", decls[1]["signature"])
        self.assertNotIn("ac_rfl", decls[1]["signature"])  # 证明体不进签名

    def test_local_search_ranking(self):
        with tempfile.TemporaryDirectory() as d:
            sub = Path(d) / "Proj"
            sub.mkdir()
            (sub / "Basic.lean").write_text(SAMPLE_LEAN, encoding="utf-8")
            (Path(d) / ".lake").mkdir()
            (Path(d) / ".lake" / "Skip.lean").write_text("theorem hidden_skip : True := trivial\n", encoding="utf-8")

            res = local_search("foo_bar", [Path(d)])
            self.assertEqual(res["hits"][0]["name"], "foo_bar")
            self.assertEqual(res["hits"][0]["score"], 100)
            self.assertEqual(res["scanned_files"], 1)  # .lake 被跳过
            self.assertEqual(res["scanned_decls"], 4)

            res = local_search("foo", [Path(d)])
            self.assertIn("foo_bar", [h["name"] for h in res["hits"]])

            res = local_search("a + b = b + a", [Path(d)])
            self.assertEqual(res["hits"][0]["name"], "baz_qux")

            self.assertEqual(local_search("no_such_symbol", [Path(d)])["hits"], [])

    def test_lean_search_tool_local_backend(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "Basic.lean").write_text(SAMPLE_LEAN, encoding="utf-8")
            ctx = ToolContext(cwd=Path(d))
            out = execute(TOOLS, "lean_search", {"query": "baz_qux", "source": "local"}, ctx)
            self.assertIn("来源 本地源码（1 条）", out)
            self.assertIn("1. baz_qux [lemma]", out)
            self.assertIn("Basic.lean:", out)
            self.assertIn("位置 Basic.lean", out)
            out = execute(TOOLS, "lean_search", {"query": "zzz_absent", "source": "local"}, ctx)
            self.assertIn("未命中", out)
            self.assertIn("错误", execute(TOOLS, "lean_search", {"query": "x", "source": "bad"}, ctx))
            self.assertIn("错误", execute(TOOLS, "lean_search", {"query": "  "}, ctx))
            self.assertIn("lean_search", [t.name for t in TOOLS])
            from leanpilot import ui

            self.assertIn("foo", ui.summarize_tool("lean_search", {"query": "foo", "source": "local"}))


class TestOnlineParsing(unittest.TestCase):
    def test_parse_leansearch(self):
        data = [
            [
                {
                    "result": {
                        "module_name": ["Mathlib", "Algebra", "Group", "Even"],
                        "kind": "theorem",
                        "name": ["Even", "add"],
                        "signature": "∀ {α : Type u_2} [inst : AddCommSemigroup α] {a b : α}, Even a → Even b → Even (a + b)",
                        "type": "∀ {α : Type u_2} [inst : AddCommSemigroup α] {a b : α}, Even a → Even b → Even (a + b)",
                        "docstring": None,
                        "informal_name": "Sum of Even Elements is Even",
                        "informal_description": "In any additive commutative semigroup ...",
                    },
                    "distance": 0.24,
                }
            ]
        ]
        hits = parse_leansearch(data)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["name"], "Even.add")
        self.assertEqual(hits[0]["module"], "Mathlib.Algebra.Group.Even")
        self.assertEqual(hits[0]["kind"], "theorem")
        self.assertIn("Even (a + b)", hits[0]["type"])
        self.assertEqual(hits[0]["doc"], "Sum of Even Elements is Even")
        self.assertEqual(parse_leansearch([]), [])
        self.assertEqual(parse_leansearch({"error": "x"}), [])

    def test_parse_loogle(self):
        data = {"count": 1, "hits": [{"name": "Nat.add_comm", "type": "∀ (n m : Nat), n + m = m + n", "module": "Init.Data.Nat.Basic", "doc": ""}]}
        hits = parse_loogle(data)
        self.assertEqual(hits[0]["name"], "Nat.add_comm")
        self.assertIn("n + m = m + n", hits[0]["type"])
        with self.assertRaises(ValueError):
            parse_loogle({})
        with self.assertRaises(ValueError):
            parse_loogle([])

    @unittest.skipUnless(os.environ.get("LEANPILOT_ONLINE_TESTS") == "1", "设 LEANPILOT_ONLINE_TESTS=1 才跑联网检索测试")
    def test_online_leansearch_live(self):
        hits = _leansearch("sum of two even numbers is even", 3)
        self.assertTrue(hits)
        self.assertTrue(any("Even" in h["name"] for h in hits))

    @unittest.skipUnless(os.environ.get("LEANPILOT_ONLINE_TESTS") == "1", "设 LEANPILOT_ONLINE_TESTS=1 才跑联网检索测试")
    def test_online_loogle_live(self):
        hits = _loogle("Nat.add_comm", 3)
        self.assertTrue(any(h["name"] == "Nat.add_comm" for h in hits))


if __name__ == "__main__":
    unittest.main()
