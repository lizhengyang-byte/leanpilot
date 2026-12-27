"""联网检索工具：web_search（搜索）与 web_fetch（抓取网页正文）。"""

from __future__ import annotations

import gzip
import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from .. import __version__
from . import Tool, ToolContext

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    f"(KHTML, like Gecko) Chrome/126.0 Safari/537.36 LeanPilot/{__version__}"
)
DEFAULT_TIMEOUT = 30
MAX_FETCH_CHARS = 20_000


# ---------------------------------------------------------------- HTTP 基础


def _http(url: str, *, data: bytes | None = None, headers: dict | None = None, timeout: int = DEFAULT_TIMEOUT):
    """发起 HTTP 请求，返回 (最终 URL, 响应头, 字节)。自动处理 gzip。"""
    hdrs = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
            raw = gzip.decompress(raw)
        return resp.geturl(), resp.headers, raw


# ---------------------------------------------------------------- 搜索


class _DuckDuckGoParser(HTMLParser):
    """解析 html.duckduckgo.com 的结果页，提取 (标题, 链接, 摘要)。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[dict] = []
        self._capture: str | None = None  # "title" | "snippet"
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        cls = attr.get("class") or ""
        if tag == "a" and "result__a" in cls:
            self.items.append({"title": "", "url": attr.get("href") or "", "snippet": ""})
            self._capture, self._buf = "title", []
        elif tag == "a" and "result__snippet" in cls and self.items:
            self._capture, self._buf = "snippet", []
        elif tag == "div" and "result__snippet" in cls:
            # 新版页面摘要改为 div.result__snippet
            if self.items and not self.items[-1]["snippet"]:
                self._capture, self._buf = "snippet", []

    def handle_data(self, data):
        if self._capture:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if not self._capture:
            return
        if self._capture == "title" and tag == "a":
            text = "".join(self._buf).strip()
            if self.items:
                self.items[-1]["title"] = re.sub(r"\s+", " ", text)
            self._capture = None
        elif self._capture == "snippet" and tag in ("a", "div", "span"):
            text = "".join(self._buf).strip()
            if self.items and not self.items[-1]["snippet"]:
                self.items[-1]["snippet"] = re.sub(r"\s+", " ", text)
            self._capture = None


def _clean_ddg_url(url: str) -> str:
    """DuckDuckGo 结果是跳转链接，取出真实地址；广告链接返回空串。"""
    if url.startswith("//"):
        url = "https:" + url
    if "duckduckgo.com/l/" in url or url.startswith("/l/"):
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        target = (qs.get("uddg") or [""])[0]
        return urllib.parse.unquote(target)
    if "duckduckgo.com/y.js" in url:
        return ""
    return url


def _search_tavily(query: str, max_results: int) -> list[dict]:
    key = os.environ["TAVILY_API_KEY"]
    body = json.dumps({"api_key": key, "query": query, "max_results": max_results}).encode()
    _, _, raw = _http(
        "https://api.tavily.com/search",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    data = json.loads(raw.decode("utf-8", errors="replace"))
    return [
        {"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", "")}
        for r in data.get("results", [])[:max_results]
    ]


def _search_brave(query: str, max_results: int) -> list[dict]:
    key = os.environ["BRAVE_SEARCH_API_KEY"]
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode(
        {"q": query, "count": max_results}
    )
    _, _, raw = _http(url, headers={"Accept": "application/json", "X-Subscription-Token": key})
    data = json.loads(raw.decode("utf-8", errors="replace"))
    return [
        {"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("description", "")}
        for r in data.get("web", {}).get("results", [])[:max_results]
    ]


def _search_ddg(query: str, max_results: int) -> list[dict]:
    body = urllib.parse.urlencode({"q": query}).encode()
    _, _, raw = _http(
        "https://html.duckduckgo.com/html/",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    parser = _DuckDuckGoParser()
    parser.feed(raw.decode("utf-8", errors="replace"))
    out: list[dict] = []
    seen: set[str] = set()
    for item in parser.items:
        url = _clean_ddg_url(item["url"])
        if not url or not url.startswith("http") or url in seen:
            continue
        seen.add(url)
        out.append({"title": item["title"] or url, "url": url, "snippet": item["snippet"]})
        if len(out) >= max_results:
            break
    return out


class _BingParser(HTMLParser):
    """解析必应结果页（li.b_algo），提取 (标题, 链接, 摘要)。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[dict] = []
        self._cur: dict | None = None
        self._li_depth = 0
        self._in_h2 = False
        self._in_title_a = False
        self._in_p = False
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        cls = (attr.get("class") or "").split()
        if self._cur is None:
            if tag == "li" and "b_algo" in cls:
                self._cur = {"title": "", "url": "", "snippet": ""}
                self._li_depth = 1
            return
        if tag == "li":
            self._li_depth += 1
        elif tag == "h2":
            self._in_h2 = True
        elif tag == "a" and self._in_h2 and not self._cur["url"]:
            self._in_title_a = True
            self._buf = []
            self._cur["url"] = attr.get("href") or ""
        elif tag == "p" and not self._cur["snippet"]:
            self._in_p = True
            self._buf = []

    def handle_data(self, data):
        if self._cur is not None and (self._in_title_a or self._in_p):
            self._buf.append(data)

    def handle_endtag(self, tag):
        if self._cur is None:
            return
        if tag == "a" and self._in_title_a:
            self._cur["title"] = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            self._in_title_a = False
        elif tag == "h2":
            self._in_h2 = False
        elif tag == "p" and self._in_p:
            text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if text and not self._cur["snippet"]:
                self._cur["snippet"] = text
            self._in_p = False
        elif tag == "li":
            self._li_depth -= 1
            if self._li_depth <= 0:
                if self._cur["url"]:
                    self.items.append(self._cur)
                self._cur = None


def _search_bing(query: str, max_results: int) -> list[dict]:
    url = "https://www.bing.com/search?" + urllib.parse.urlencode({"q": query, "count": max_results})
    _, _, raw = _http(url, headers={"Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
    parser = _BingParser()
    parser.feed(raw.decode("utf-8", errors="replace"))
    out: list[dict] = []
    seen: set[str] = set()
    for item in parser.items:
        if not item["url"].startswith("http") or item["url"] in seen:
            continue
        seen.add(item["url"])
        out.append(item)
        if len(out) >= max_results:
            break
    return out


def web_search(ctx: ToolContext, query: str, max_results: int = 5) -> str:
    q = str(query).strip()
    if not q:
        return "错误：query 不能为空。"
    try:
        max_results = max(1, min(int(max_results or 5), 10))
    except (TypeError, ValueError):
        max_results = 5

    # 优先级：用户自配的付费/授权服务 > 免密钥网页解析（DuckDuckGo → 必应）
    providers = []
    if os.environ.get("TAVILY_API_KEY"):
        providers.append(("Tavily", _search_tavily))
    if os.environ.get("BRAVE_SEARCH_API_KEY"):
        providers.append(("Brave", _search_brave))
    providers.append(("DuckDuckGo", _search_ddg))
    providers.append(("Bing", _search_bing))

    errors: list[str] = []
    for name, fn in providers:
        try:
            results = fn(q, max_results)
        except Exception as exc:  # noqa: BLE001 - 逐级降级
            errors.append(f"{name}: {exc}")
            continue
        if not results:
            errors.append(f"{name}: 无结果")
            continue
        lines = [f"搜索：{q}（来源 {name}，{len(results)} 条）"]
        for i, r in enumerate(results, 1):
            lines.append(f"{i}. {r['title']}\n   {r['url']}")
            if r.get("snippet"):
                lines.append(f"   {r['snippet']}")
        return "\n".join(lines)
    return "搜索失败：" + "；".join(errors)


# ---------------------------------------------------------------- 抓取


class _TextExtractor(HTMLParser):
    """把 HTML 抽成可读纯文本：去脚本样式，块级标签换行，保留标题。"""

    SKIP = {"script", "style", "noscript", "svg", "canvas", "template"}
    BLOCK = {
        "p", "div", "br", "li", "ul", "ol", "tr", "table", "section", "article",
        "header", "footer", "pre", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title: str = ""
        self._skip_depth = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip_depth:
            self._skip_depth -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif self._skip_depth == 0:
            self.parts.append(data)

    def text(self) -> str:
        raw = html.unescape("".join(self.parts))
        raw = re.sub(r"[ \t\r\f\v]+", " ", raw)
        raw = re.sub(r" *\n *", "\n", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def web_fetch(ctx: ToolContext, url: str, max_chars: int = MAX_FETCH_CHARS) -> str:
    raw_url = str(url).strip()
    parsed = urllib.parse.urlparse(raw_url)
    if parsed.scheme not in ("http", "https"):
        return "错误：仅支持 http/https 链接。"

    try:
        max_chars = max(1000, min(int(max_chars or MAX_FETCH_CHARS), 100_000))
    except (TypeError, ValueError):
        max_chars = MAX_FETCH_CHARS

    try:
        final_url, headers, raw = _http(raw_url)
    except urllib.error.HTTPError as exc:
        return f"抓取失败：HTTP {exc.code} {exc.reason}（{raw_url}）"
    except Exception as exc:  # noqa: BLE001
        return f"抓取失败：{type(exc).__name__}: {exc}"

    ctype = (headers.get("Content-Type") or "").lower()
    if "pdf" in ctype:
        return "错误：暂不支持解析 PDF，请改用其他来源或后续版本。"

    charset = headers.get_content_charset() if hasattr(headers, "get_content_charset") else None
    text_raw = raw.decode(charset or "utf-8", errors="replace")

    title = ""
    if "html" in ctype or text_raw.lstrip().lower().startswith(("<!doctype html", "<html")):
        extractor = _TextExtractor()
        try:
            extractor.feed(text_raw)
        except Exception:  # noqa: BLE001 - 解析异常时退回粗暴去标签
            pass
        body = extractor.text()
        title = re.sub(r"\s+", " ", extractor.title).strip()
        if not body:
            body = re.sub(r"<[^>]+>", " ", text_raw)
            body = re.sub(r"\s+", " ", html.unescape(body)).strip()
    else:
        body = text_raw.strip()

    total = len(body)
    if total > max_chars:
        body = body[:max_chars] + f"\n...（已截断，全文约 {total} 字符）"

    header = f"URL: {final_url}\n"
    if title:
        header += f"标题: {title}\n"
    return header + "\n" + body


WEB_TOOLS: list[Tool] = [
    Tool(
        name="web_search",
        description=(
            "联网搜索，返回若干条「标题 / 链接 / 摘要」。用于查文档、论文、Mathlib 名称、报错信息等。"
            "自动按序尝试：Tavily（TAVILY_API_KEY）→ Brave（BRAVE_SEARCH_API_KEY）→ DuckDuckGo → 必应。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"},
                "max_results": {"type": "integer", "description": "返回条数，默认 5，上限 10"},
            },
            "required": ["query"],
        },
        handler=web_search,
    ),
    Tool(
        name="web_fetch",
        description="抓取指定 URL 的网页，抽取正文纯文本，用于精读文档、论文页面或搜索结果。",
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "http/https 链接"},
                "max_chars": {"type": "integer", "description": "返回正文的最大字符数，默认 20000"},
            },
            "required": ["url"],
        },
        handler=web_fetch,
    ),
]