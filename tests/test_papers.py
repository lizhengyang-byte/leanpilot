"""论文检索与 LaTeX 解析测试：arXiv / S2 解析、e-print 解包、定理抽取、工具入口。"""

import gzip
import io
import os
import tarfile
import tempfile
import unittest
from pathlib import Path

from leanpilot.tools import ToolContext, default_tools, execute
from leanpilot.tools.papers import (
    PaperSourceError,
    extract_arxiv_id,
    extract_theorems,
    parse_arxiv_feed,
    parse_newtheorems,
    parse_s2_response,
    pick_main_tex,
    strip_latex_comments,
    unpack_tex_source,
)

TOOLS = default_tools()

SAMPLE_TEX = r"""\documentclass{article}
\usepackage{amsthm}
\newtheorem{thm}{Theorem}[section]
\newtheorem{lem}{Lemma}[section]
\newtheorem{mydef}{Custom Definition}
\begin{document}
\section{Main}
% \begin{theorem} commented out, must be ignored \end{theorem}
\begin{thm}[Prime Number Theorem]\label{thm:pnt}
For every $\varepsilon>0$ there is $N$ such that $\pi(x) = \operatorname{li}(x) + O(x e^{-c\sqrt{\log x}})$.
\end{thm}
\begin{proof}
By the zero-free region \cite{Hadamard}, see Theorem~\ref{thm:pnt}.
\end{proof}
\begin{lem}
For $n \ge 1$, $\sum_{d \mid n} \mu(d) = 0$.
\end{lem}
\begin{mydef}
A function $f$ is multiplicative if $f(mn)=f(m)f(n)$ whenever $\gcd(m,n)=1$.
\end{mydef}
\begin{equation}
a^2 + b^2 = c^2
\end{equation}
\end{document}
"""

ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/1510.03465v2</id>
    <title>A Simple Proof Of The Prime Number Theorem</title>
    <published>2015-10-09T16:00:00Z</published>
    <summary>It is shown that simple properties suffice.</summary>
    <author><name>John Doe</name></author>
    <author><name>Jane Roe</name></author>
    <link href="https://arxiv.org/abs/1510.03465v2" rel="alternate" type="text/html"/>
    <link href="https://arxiv.org/pdf/1510.03465v2" rel="related" type="application/pdf" title="pdf"/>
    <category term="math.NT" scheme="http://arxiv.org/schemas/atom"/>
    <arxiv:primary_category term="math.NT"/>
  </entry>
</feed>
"""


def _make_tar_gz(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class TestParseOnline(unittest.TestCase):
    def test_extract_arxiv_id(self):
        self.assertEqual(extract_arxiv_id("1510.03465"), "1510.03465")
        self.assertEqual(extract_arxiv_id("1510.03465v2"), "1510.03465v2")
        self.assertEqual(extract_arxiv_id("arXiv:1510.03465"), "1510.03465")
        self.assertEqual(extract_arxiv_id("https://arxiv.org/abs/1510.03465v1"), "1510.03465v1")
        self.assertEqual(extract_arxiv_id("https://arxiv.org/pdf/1510.03465.pdf"), "1510.03465")
        self.assertEqual(extract_arxiv_id("math/0601001"), "math/0601001")
        self.assertIsNone(extract_arxiv_id("prime number theorem"))
        self.assertIsNone(extract_arxiv_id(""))

    def test_parse_arxiv_feed(self):
        items = parse_arxiv_feed(ARXIV_XML)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it["id"], "1510.03465v2")
        self.assertEqual(it["title"], "A Simple Proof Of The Prime Number Theorem")
        self.assertEqual(it["authors"], ["John Doe", "Jane Roe"])
        self.assertEqual(it["year"], "2015")
        self.assertEqual(it["primary_category"], "math.NT")
        self.assertEqual(it["url"], "https://arxiv.org/abs/1510.03465v2")
        self.assertEqual(it["pdf_url"], "https://arxiv.org/pdf/1510.03465v2")
        self.assertIn("simple properties", it["abstract"])
        with self.assertRaises(PaperSourceError):
            parse_arxiv_feed("not xml")

    def test_parse_s2(self):
        data = {
            "data": [
                {
                    "title": "Prime Number Theorem",
                    "authors": [{"name": "A. Author"}],
                    "year": 2020,
                    "abstract": "We prove PNT.",
                    "externalIds": {"ArXiv": "1510.03465"},
                    "openAccessPdf": {"url": "https://example.org/a.pdf"},
                    "venue": "Journal",
                    "citationCount": 12,
                    "url": "https://www.semanticscholar.org/paper/abc",
                }
            ]
        }
        items = parse_s2_response(data)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "1510.03465")
        self.assertEqual(items[0]["authors"], ["A. Author"])
        self.assertEqual(items[0]["year"], "2020")
        self.assertEqual(items[0]["pdf_url"], "https://example.org/a.pdf")
        self.assertEqual(parse_s2_response(None), [])


class TestSourceUnpack(unittest.TestCase):
    def test_tar_gz(self):
        raw = _make_tar_gz({"main.tex": b"\\documentclass{article}\\begin{document}hi\\end{document}", "sec1.tex": b"x", "fig.png": b"\x89PNG"})
        files = unpack_tex_source(raw)
        self.assertIn("main.tex", files)
        self.assertIn("sec1.tex", files)
        self.assertNotIn("fig.png", files)
        self.assertEqual(pick_main_tex(files), "main.tex")

    def test_single_gz(self):
        raw = gzip.compress(b"\\documentclass{article} hello")
        files = unpack_tex_source(raw)
        self.assertEqual(list(files), ["main.tex"])
        self.assertIn("hello", files["main.tex"])

    def test_plain_and_pdf(self):
        files = unpack_tex_source(b"\\begin{theorem} x \\end{theorem}")
        self.assertIn("main.tex", files)
        with self.assertRaises(PaperSourceError):
            unpack_tex_source(b"%PDF-1.7 ...")
        with self.assertRaises(PaperSourceError):
            unpack_tex_source(b"")


class TestLatexTheorems(unittest.TestCase):
    def test_strip_comments(self):
        self.assertEqual(strip_latex_comments("a % gone\nb 50\\% kept"), "a \nb 50\\% kept")

    def test_newtheorems(self):
        envs = parse_newtheorems(SAMPLE_TEX)
        self.assertEqual(envs["thm"], "Theorem")
        self.assertEqual(envs["mydef"], "Custom Definition")

    def test_extract_theorems(self):
        thms = extract_theorems(SAMPLE_TEX)
        self.assertEqual([t["env"] for t in thms], ["thm", "lem", "mydef"])
        self.assertEqual([t["kind"] for t in thms], ["Theorem", "Lemma", "Custom Definition"])
        first = thms[0]
        self.assertEqual(first["title"], "Prime Number Theorem")
        self.assertEqual(first["label"], "thm:pnt")
        self.assertIn("For every", first["statement"])
        self.assertIn("li", first["statement"])
        self.assertNotIn("\\label", first["statement"])
        self.assertNotIn("Hadamard", first["statement"])  # proof 不进定理
        self.assertGreater(first["line"], 1)
        self.assertIn("multiplicative", thms[2]["statement"])

    def test_parenthesized_title_and_normalfont(self):
        tex = r"\begin{theorem} \label{t1} {\normalfont (Main Result) } Let $x$ be large. \end{theorem}"
        t = extract_theorems(tex)[0]
        self.assertEqual(t["title"], "Main Result")
        self.assertEqual(t["label"], "t1")
        self.assertEqual(t["statement"], "Let $x$ be large.")
        self.assertNotIn("normalfont", t["statement"])
        # 命令参数与上下标的花括号不得被拆
        tex2 = r"\begin{lemma} $\frac{x}{\log x} + o^{\beta}$ \end{lemma}"
        t2 = extract_theorems(tex2)[0]
        self.assertIn(r"\frac{x}{\log x}", t2["statement"])
        self.assertIn("o^{\\beta}", t2["statement"])

    def test_statement_truncated(self):
        long_tex = "\\begin{theorem} " + "word " * 400 + "\\end{theorem}"
        t = extract_theorems(long_tex)[0]
        self.assertLessEqual(len(t["statement"]), 700)


class TestPaperTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "paper.tex").write_text(SAMPLE_TEX, encoding="utf-8")
        self.ctx = ToolContext(cwd=self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_registration_and_ui(self):
        names = [t.name for t in TOOLS]
        self.assertIn("paper_search", names)
        self.assertIn("paper_theorems", names)
        from leanpilot import ui

        self.assertIn("pnt", ui.summarize_tool("paper_search", {"query": "pnt"}))
        self.assertIn("paper.tex", ui.summarize_tool("paper_theorems", {"target": "paper.tex"}))

    def test_local_tex_theorems(self):
        out = execute(TOOLS, "paper_theorems", {"target": "paper.tex"}, self.ctx)
        self.assertIn("本地文件 paper.tex", out)
        self.assertIn("定理类环境共 3 条", out)
        self.assertIn("Theorem 1，Lemma 1，Custom Definition 1", out)
        self.assertIn("1. [thm→Theorem]「Prime Number Theorem」 [thm:pnt]", out)
        self.assertIn("match_mathlib=true", out)
        self.assertNotIn("Hadamard", out)

        out = execute(TOOLS, "paper_theorems", {"target": "paper.tex", "max_items": 1}, self.ctx)
        self.assertIn("另有 2 条未列出", out)
        self.assertNotIn("2. [lem→Lemma]", out)

    def test_save_tex(self):
        out = execute(TOOLS, "paper_theorems", {"target": "paper.tex", "save_tex": "out/merged.tex"}, self.ctx)
        self.assertIn("已保存", out)
        saved = (self.root / "out" / "merged.tex").read_text(encoding="utf-8")
        self.assertIn("Prime Number Theorem", saved)

    def test_errors(self):
        self.assertIn("错误", execute(TOOLS, "paper_theorems", {"target": "no_such_paper"}, self.ctx))
        self.assertIn("错误", execute(TOOLS, "paper_theorems", {"target": "  "}, self.ctx))
        self.assertIn("错误", execute(TOOLS, "paper_search", {"query": "  "}, self.ctx))
        self.assertIn("source 只能是", execute(TOOLS, "paper_search", {"query": "x", "source": "bad"}, self.ctx))

    def test_no_theorems(self):
        (self.root / "plain.tex").write_text("\\documentclass{article}\n\\begin{document}text\\end{document}\n", encoding="utf-8")
        out = execute(TOOLS, "paper_theorems", {"target": "plain.tex"}, self.ctx)
        self.assertIn("未抽取到定理类环境", out)


ONLINE = os.environ.get("LEANPILOT_ONLINE_TESTS") == "1"


class TestPaperOnline(unittest.TestCase):
    @unittest.skipUnless(ONLINE, "设 LEANPILOT_ONLINE_TESTS=1 才跑联网论文测试")
    def test_online_arxiv_search_live(self):
        from leanpilot.tools.papers import _arxiv_search

        hits = _arxiv_search("prime number theorem", 3)
        self.assertTrue(hits)
        self.assertTrue(any(h["id"] for h in hits))

    @unittest.skipUnless(ONLINE, "设 LEANPILOT_ONLINE_TESTS=1 才跑联网论文测试")
    def test_online_paper_theorems_live(self):
        with tempfile.TemporaryDirectory() as d:
            ctx = ToolContext(cwd=Path(d))
            out = execute(TOOLS, "paper_theorems", {"target": "1510.03465", "max_items": 3}, ctx)
            self.assertIn("论文 1510.03465", out)
            self.assertIn("定理类环境共", out)


if __name__ == "__main__":
    unittest.main()
