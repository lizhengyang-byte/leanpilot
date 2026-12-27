import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from leanpilot.tools import ToolContext, default_tools, execute
from leanpilot.tools.web import _BingParser, _DuckDuckGoParser, _TextExtractor, _clean_ddg_url

TOOLS = default_tools()
CTX = ToolContext(cwd=Path(tempfile.mkdtemp()))


class FakeHeaders:
    def __init__(self, ctype):
        self._c = ctype

    def get(self, k, d=None):
        return self._c if k.lower() == "content-type" else d

    def get_content_charset(self):
        return None


class FakeResp:
    def __init__(self, body: bytes, ctype="text/html; charset=utf-8", url="https://example.com/final"):
        self._body = body
        self.headers = FakeHeaders(ctype)
        self._url = url

    def read(self):
        return self._body

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestExtractor(unittest.TestCase):
    def test_html_to_text(self):
        html = "<html><head><title>标题 A</title><style>.x{}</style></head><body><h1>Hello</h1><script>bad()</script><p>Lean 4 &amp; Mathlib</p></body></html>"
        ex = _TextExtractor()
        ex.feed(html)
        text = ex.text()
        self.assertIn("Hello", text)
        self.assertIn("Lean 4 & Mathlib", text)
        self.assertNotIn("bad()", text)
        self.assertNotIn(".x{}", text)
        self.assertEqual(ex.title.strip(), "标题 A")


class TestDDG(unittest.TestCase):
    def test_parse_results_and_decode_redirect(self):
        target = "https://lean-lang.org/doc"
        href = "//duckduckgo.com/l/?uddg=" + quote(target, safe="")
        html = (
            f'<a rel="nofollow" class="result__a" href="{href}">Lean <b>Docs</b></a>'
            '<a class="result__snippet" href="x">The Lean 4 documentation.</a>'
            '<a rel="nofollow" class="result__a" href="https://duckduckgo.com/y.js?ad=1">Ad</a>'
        )
        p = _DuckDuckGoParser()
        p.feed(html)
        self.assertEqual(p.items[0]["title"], "Lean Docs")
        self.assertEqual(_clean_ddg_url(p.items[0]["url"]), target)
        self.assertEqual(p.items[0]["snippet"], "The Lean 4 documentation.")
        self.assertEqual(_clean_ddg_url(p.items[1]["url"]), "")


class TestBing(unittest.TestCase):
    def test_parse_b_algo(self):
        html = (
            '<ol><li class="b_algo"><h2><a href="https://lean-lang.org/">Lean <strong>Lang</strong></a></h2>'
            '<div class="b_caption"><p class="b_lineclamp2">Lean is a proof assistant.</p></div>'
            '<ul><li><a href="https://other">sub</a></li></ul></li>'
            '<li class="b_algo"><h2><a href="https://mathlib.org/">Mathlib</a></h2>'
            '<p>Mathlib docs.</p></li></ol>'
        )
        p = _BingParser()
        p.feed(html)
        self.assertEqual(len(p.items), 2)
        self.assertEqual(p.items[0]["title"], "Lean Lang")
        self.assertEqual(p.items[0]["url"], "https://lean-lang.org/")
        self.assertEqual(p.items[0]["snippet"], "Lean is a proof assistant.")
        self.assertEqual(p.items[1]["snippet"], "Mathlib docs.")


class TestWebFetch(unittest.TestCase):
    def test_fetch_html_extracts_text(self):
        resp = FakeResp("<html><title>T</title><body><p>hello web</p></body></html>".encode())
        with mock.patch("urllib.request.urlopen", return_value=resp):
            out = execute(TOOLS, "web_fetch", {"url": "https://example.com"}, CTX)
        self.assertIn("URL: https://example.com/final", out)
        self.assertIn("标题: T", out)
        self.assertIn("hello web", out)

    def test_fetch_rejects_non_http(self):
        out = execute(TOOLS, "web_fetch", {"url": "file:///etc/passwd"}, CTX)
        self.assertIn("仅支持 http/https", out)

    def test_fetch_truncates(self):
        body = ("<p>" + "a" * 5000 + "</p>").encode()
        resp = FakeResp(body)
        with mock.patch("urllib.request.urlopen", return_value=resp):
            out = execute(TOOLS, "web_fetch", {"url": "https://example.com", "max_chars": 1000}, CTX)
        self.assertIn("已截断", out)

    def test_fetch_pdf_rejected(self):
        resp = FakeResp(b"%PDF-1.4", ctype="application/pdf")
        with mock.patch("urllib.request.urlopen", return_value=resp):
            out = execute(TOOLS, "web_fetch", {"url": "https://example.com/a.pdf"}, CTX)
        self.assertIn("PDF", out)


class TestWebSearch(unittest.TestCase):
    def test_search_parses_ddg(self):
        href = "//duckduckgo.com/l/?uddg=" + quote("https://wiki.lean-lang.org", safe="")
        page = (
            f'<a class="result__a" href="{href}">Lean Wiki</a>'
            '<a class="result__snippet">Great wiki</a>'
        ).encode()
        resp = FakeResp(page, ctype="text/html")
        env = {"NO_PROXY": "*"}
        with mock.patch.dict("os.environ", env, clear=True), mock.patch("urllib.request.urlopen", return_value=resp):
            out = execute(TOOLS, "web_search", {"query": "lean wiki", "max_results": 3}, CTX)
        self.assertIn("Lean Wiki", out)
        self.assertIn("https://wiki.lean-lang.org", out)
        self.assertIn("Great wiki", out)

    def test_search_empty_query(self):
        out = execute(TOOLS, "web_search", {"query": "  "}, CTX)
        self.assertIn("不能为空", out)

    def test_search_error_reported(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("network down")):
            out = execute(TOOLS, "web_search", {"query": "x"}, CTX)
        self.assertIn("搜索失败", out)
        self.assertIn("network down", out)


if __name__ == "__main__":
    unittest.main()