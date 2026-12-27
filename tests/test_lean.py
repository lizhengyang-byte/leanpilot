"""Lean 工具层测试：解析单测 + 真实 Lean 4 集成测试（未安装 Lean 时自动跳过）。"""

import shutil
import tempfile
import unittest
from pathlib import Path

from leanpilot import ui
from leanpilot.lean_lsp import close_sessions, find_lean_tool
from leanpilot.tools import ToolContext, default_tools, execute
from leanpilot.tools.lean import parse_diagnostics

TOOLS = default_tools()

LAKE_FAIL_SAMPLE = """✖ [2/5] Building Demo
trace: .> LEAN_PATH=…/.lake/build/lib/lean lean --json Demo.lean
error: Demo.lean:4:2: omega could not prove the goal:

  a ≥ b
h✝ : False
⊢ a < b

warning: Demo.lean:7:8: This simp argument is unused:
  Nat.add_succ

Hint: Try `simp` without it.
Some required targets logged failures:
- Demo
error: build failed
"""

LEAN_FAIL_SAMPLE = """Demo.lean:4:2: error: omega could not prove the goal:
Lean demo.lean:9:0: warning: declaration uses `sorry`
C:\\work\\demo.lean:3:1: error: unknown identifier 'foo'
"""

LEAN_OK_SAMPLE = ""


class TestParseDiagnostics(unittest.TestCase):
    def test_lake_style_multiline(self):
        diags = parse_diagnostics(LAKE_FAIL_SAMPLE)
        self.assertEqual([d["severity"] for d in diags], ["error", "warning"])
        e, w = diags
        self.assertEqual((e["file"], e["line"], e["col"]), ("Demo.lean", 4, 2))
        self.assertIn("omega could not prove the goal", e["message"])
        self.assertIn("⊢ a < b", e["message"])  # 多行续行合并
        self.assertEqual((w["file"], w["line"], w["col"]), ("Demo.lean", 7, 8))
        self.assertIn("Hint: Try", w["message"])

    def test_lean_style_and_windows_path(self):
        diags = parse_diagnostics(LEAN_FAIL_SAMPLE)
        self.assertEqual(len(diags), 3)
        self.assertEqual(diags[0]["severity"], "error")
        self.assertEqual(diags[1]["severity"], "warning")
        self.assertEqual((diags[2]["file"], diags[2]["line"], diags[2]["col"]), ("C:\\work\\demo.lean", 3, 1))
        self.assertIn("unknown identifier", diags[2]["message"])

    def test_clean_output(self):
        self.assertEqual(parse_diagnostics(LEAN_OK_SAMPLE), [])
        self.assertEqual(parse_diagnostics("✔ [1/1] Built Demo (1.2s)\nBuild completed successfully."), [])


class TestRegistration(unittest.TestCase):
    def test_lean_tools_registered(self):
        names = [t.name for t in TOOLS]
        for n in ("lean_build", "lean_check", "lean_diagnostics", "lean_goal", "lean_step"):
            self.assertIn(n, names)

    def test_ui_summary(self):
        self.assertIn("Demo.Basic", ui.summarize_tool("lean_build", {"targets": "Demo.Basic"}))
        self.assertEqual(ui.summarize_tool("lean_check", {"path": "a.lean"}), "a.lean")
        self.assertEqual(ui.summarize_tool("lean_goal", {"path": "a.lean", "line": 3, "column": 5}), "a.lean:3:5")
        self.assertIn("omega", ui.summarize_tool("lean_step", {"path": "a.lean", "line": 2, "tactic": "omega"}))

    def test_confirm_gate_for_build_and_check(self):
        asked = []

        def deny(name, summary):
            asked.append(name)
            return False

        ctx = ToolContext(cwd=Path(tempfile.mkdtemp()), confirm=deny)
        self.assertIn("拒绝", execute(TOOLS, "lean_build", {}, ctx))
        self.assertIn("拒绝", execute(TOOLS, "lean_check", {"path": "a.lean"}, ctx))
        self.assertEqual(asked, ["lean_build", "lean_check"])


HAVE_LEAN = find_lean_tool("lean") is not None and find_lean_tool("lake") is not None

DEMO_GOOD = "theorem demo_ok (n : Nat) : n + 0 = n := by\n  omega\n"
DEMO_BAD = "theorem demo_bad (n : Nat) : n + 1 = n := by\n  omega\n\ntheorem demo_ok (n : Nat) : n + 0 = n := by\n  simp [Nat.add_succ]\n"


@unittest.skipUnless(HAVE_LEAN, "未安装 Lean 4 工具链（lean / lake），跳过集成测试")
class TestLeanIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="lp_lean_"))
        (cls.root / "lakefile.toml").write_text(
            'name = "demo"\nversion = "0.1.0"\ndefaultTargets = ["Demo"]\n\n[[lean_lib]]\nname = "Demo"\n',
            encoding="utf-8",
        )
        (cls.root / "Demo.lean").write_text(DEMO_GOOD, encoding="utf-8")
        cls.ctx = ToolContext(cwd=cls.root)

    @classmethod
    def tearDownClass(cls):
        close_sessions()
        shutil.rmtree(cls.root, ignore_errors=True)

    def _write(self, name, content):
        (self.root / name).write_text(content, encoding="utf-8")

    def test_1_build_success_then_failure(self):
        out = execute(TOOLS, "lean_build", {}, self.ctx)
        self.assertIn("lake build：成功", out)
        self.assertIn("错误 0", out)

        self._write("Demo.lean", DEMO_BAD)
        try:
            out = execute(TOOLS, "lean_build", {"timeout": 300}, self.ctx)
            self.assertIn("lake build：失败", out)
            self.assertIn("[error]", out)
            self.assertIn("[warning]", out)
            self.assertIn("Demo.lean:", out)
        finally:
            self._write("Demo.lean", DEMO_GOOD)

    def test_1b_build_without_default_targets_is_flagged(self):
        with tempfile.TemporaryDirectory() as d2:
            (Path(d2) / "lakefile.toml").write_text(
                'name = "np"\nversion = "0.1.0"\n\n[[lean_lib]]\nname = "Np"\n', encoding="utf-8"
            )
            out = execute(TOOLS, "lean_build", {}, ToolContext(cwd=Path(d2)))
            self.assertIn("lake build：成功", out)
            self.assertIn("没有构建任何目标", out)

    def test_2_check_good_and_bad_file(self):
        self._write("Good.lean", "theorem add_zero' (n : Nat) : n + 0 = n := by\n  omega\n")
        out = execute(TOOLS, "lean_check", {"path": "Good.lean"}, self.ctx)
        self.assertIn("成功", out)
        self.assertIn("错误 0", out)

        self._write("Bad.lean", "theorem bad (n : Nat) : n + 1 = n := by\n  omega\n")
        out = execute(TOOLS, "lean_check", {"path": "Bad.lean"}, self.ctx)
        self.assertIn("失败", out)
        self.assertIn("[error]", out)
        self.assertIn("Bad.lean:2:2", out)

        self.assertIn("不存在", execute(TOOLS, "lean_check", {"path": "no_such.lean"}, self.ctx))

    def test_3_lsp_diagnostics(self):
        self._write("DiagClean.lean", DEMO_GOOD)
        out = execute(TOOLS, "lean_diagnostics", {"path": "DiagClean.lean"}, self.ctx)
        self.assertIn("错误 0，警告 0（通过）", out)

        self._write("DiagBad.lean", DEMO_BAD)
        out = execute(TOOLS, "lean_diagnostics", {"path": "DiagBad.lean"}, self.ctx)
        self.assertIn("错误 1", out)
        self.assertIn("[error]", out)
        self.assertIn("[warning]", out)
        self.assertRegex(out, r"2:\d+ \[error\]")
        self.assertRegex(out, r"5:\d+ \[warning\]")

    def test_4_goal(self):
        self._write(
            "Goals.lean",
            "theorem add_zero'' (n : Nat) : n + 0 = n := by\n  induction n with\n  | zero => rfl\n  | succ k ih => rfl\n",
        )
        out = execute(TOOLS, "lean_goal", {"path": "Goals.lean", "line": 2, "column": 1}, self.ctx)
        self.assertIn("证明目标", out)
        self.assertIn("⊢", out)
        self.assertIn("n + 0 = n", out)
        self.assertNotIn("```", out)

        out = execute(TOOLS, "lean_goal", {"path": "Goals.lean", "line": 900}, self.ctx)
        self.assertIn("没有证明目标", out)

        self.assertIn("≥ 1", execute(TOOLS, "lean_goal", {"path": "Goals.lean", "line": 0}, self.ctx))

    def test_5_step_success_and_failure(self):
        self._write("Step.lean", "theorem t (a b : Nat) : a + b = b + a := by\n  skip\n")
        out = execute(TOOLS, "lean_step", {"path": "Step.lean", "line": 2, "tactic": "omega"}, self.ctx)
        self.assertIn("已在第 3 行试跑 tactic：omega", out)
        self.assertIn("缩进 2", out)
        self.assertIn("无剩余目标", out)
        self.assertIn("无错误、无警告", out)
        # 不写回原文件，临时文件已清理
        self.assertEqual((self.root / "Step.lean").read_text(encoding="utf-8"),
                         "theorem t (a b : Nat) : a + b = b + a := by\n  skip\n")
        self.assertFalse((self.root / ".leanpilot_step_Step.lean").exists())

        out = execute(TOOLS, "lean_step", {"path": "Step.lean", "line": 2, "tactic": "not_a_tactic_xyz"}, self.ctx)
        self.assertIn("[error]", out)
        self.assertIn("插入行及之后的诊断", out)

        # 行尾为 `by` 时缩进加 2
        self._write("StepBy.lean", "theorem t2 (a b : Nat) : a + b = b + a := by\n  omega\n")
        out = execute(TOOLS, "lean_step", {"path": "StepBy.lean", "line": 1, "tactic": "omega"}, self.ctx)
        self.assertIn("已在第 2 行试跑", out)
        self.assertIn("缩进 2", out)

        self.assertIn("超出文件行数", execute(TOOLS, "lean_step", {"path": "Step.lean", "line": 99, "tactic": "omega"}, self.ctx))
        self.assertIn("单行", execute(TOOLS, "lean_step", {"path": "Step.lean", "line": 1, "tactic": "a\nb"}, self.ctx))

    def test_6_step_replace_mode_and_hint(self):
        self._write("StepReplace.lean", "theorem t3 (a b : Nat) : a + b = b + a := by\n  sorry\n")
        out = execute(
            TOOLS, "lean_step", {"path": "StepReplace.lean", "line": 2, "tactic": "omega", "mode": "replace"}, self.ctx
        )
        self.assertIn("第 2 行用 tactic 替换并试跑：omega", out)
        self.assertIn("无剩余目标", out)
        self.assertIn("无错误、无警告", out)
        self.assertEqual((self.root / "StepReplace.lean").read_text(encoding="utf-8"),
                         "theorem t3 (a b : Nat) : a + b = b + a := by\n  sorry\n")

        # 在 sorry 之后插入会报 No goals to be solved，并给出改用 replace 的提示
        out = execute(TOOLS, "lean_step", {"path": "StepReplace.lean", "line": 2, "tactic": "rfl"}, self.ctx)
        self.assertIn("No goals to be solved", out)
        self.assertIn("mode=replace", out)

        self.assertIn("mode 只能是", execute(TOOLS, "lean_step", {"path": "StepReplace.lean", "line": 2, "tactic": "rfl", "mode": "x"}, self.ctx))


if __name__ == "__main__":
    unittest.main()
