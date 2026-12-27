"""论文检索与 LaTeX 源解析：paper_search（arXiv / Semantic Scholar）+ paper_theorems。

- paper_search   ：按关键词（或 arXiv id）检索论文，返回标题、作者、年份、链接、摘要
- paper_theorems ：下载 arXiv 论文的 LaTeX 源（e-print），抽取定理类环境（theorem / lemma / definition …）
                   清单；可选 match_mathlib=true，用 LeanSearch 为每条定理找候选 Mathlib 声明
纯标准库实现：Atom XML 用 xml.etree，e-print 用 tarfile / gzip，LaTeX 用正则解析。
"""

from __future__ import annotations

import gzip
import io
import json
import os
import re
import tarfile
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from . import Tool, ToolContext
from .fs import _resolve
from .lean_search import _leansearch
from .web import _http

ARXIV_API = os.environ.get("LEANPILOT_ARXIV_API_URL", "https://export.arxiv.org/api/query")
ARXIV_EPRINT = os.environ.get("LEANPILOT_ARXIV_EPRINT_URL", "https://arxiv.org/e-print")
S2_API = os.environ.get("LEANPILOT_S2_URL", "https://api.semanticscholar.org/graph/v1/paper/search")

_ATOM = "{http://www.w3.org/2005/Atom}"
_ARXIV = "{http://arxiv.org/schemas/atom}"

MAX_SOURCE_BYTES = 5_000_000  # 单个论文 LaTeX 源合计上限（防止异常大包）
MAX_SOURCE_FILES = 200
MAX_STATEMENT_CHARS = 700
MATHLIB_MATCH_LIMIT = 6  # match_mathlib=true 时最多对几条定理做在线匹配

# 常见定理类环境（含 amsthm 惯例缩写）；\newtheorem 自定义的会在解析时追加
DEFAULT_THEOREM_ENVS = {
    "theorem": "Theorem",
    "thm": "Theorem",
    "mainthm": "Main Theorem",
    "lemma": "Lemma",
    "lem": "Lemma",
    "proposition": "Proposition",
    "prop": "Proposition",
    "corollary": "Corollary",
    "cor": "Corollary",
    "definition": "Definition",
    "defn": "Definition",
    "dfn": "Definition",
    "conjecture": "Conjecture",
    "conj": "Conjecture",
    "claim": "Claim",
    "remark": "Remark",
    "rem": "Remark",
    "example": "Example",
    "exa": "Example",
    "observation": "Observation",
    "fact": "Fact",
}


class PaperSourceError(ValueError):
    """论文源不可用（例如只提供 PDF、下载失败、内容损坏）。"""


# ---------------------------------------------------------------- 纯函数：arXiv / S2 解析


def extract_arxiv_id(text: str) -> str | None:
    """从 arXiv id、arXiv: 前缀或 arxiv.org 链接中提取 id（保留版本号，如 1510.03465v2）。"""
    s = str(text or "").strip()
    if not s:
        return None
    m = re.search(r"arxiv\.org/(?:abs|pdf|html|e-print|format)/([A-Za-z\-]+(?:\.[A-Z]{2})?/\d{7}|\d{4}\.\d{4,5})(v\d+)?", s)
    if m:
        return m.group(1) + (m.group(2) or "")
    m = re.search(r"arXiv:\s*([A-Za-z\-]+(?:\.[A-Z]{2})?/\d{7}|\d{4}\.\d{4,5})(v\d+)?", s, re.I)
    if m:
        return m.group(1) + (m.group(2) or "")
    m = re.fullmatch(r"(?:https?://)?(?:www\.)?arxiv\.org/[\w./-]+?([A-Za-z\-]+(?:\.[A-Z]{2})?/\d{7}|\d{4}\.\d{4,5})(v\d+)?/?", s, re.I)
    if m:
        return m.group(1) + (m.group(2) or "")
    m = re.fullmatch(r"([A-Za-z\-]+(?:\.[A-Z]{2})?/\d{7}|\d{4}\.\d{4,5})(v\d+)?", s)
    if m:
        return m.group(1) + (m.group(2) or "")
    return None


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def parse_arxiv_feed(xml_text: str) -> list[dict]:
    """解析 arXiv API 的 Atom XML，返回论文元数据列表。"""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise PaperSourceError(f"arXiv 返回不是合法 XML：{exc}") from None
    out: list[dict] = []
    for entry in root.findall(_ATOM + "entry"):
        raw_id = _squash(entry.findtext(_ATOM + "id") or "")
        aid = extract_arxiv_id(raw_id) or raw_id.rsplit("/", 1)[-1]
        title = _squash(entry.findtext(_ATOM + "title") or "")
        summary = _squash(entry.findtext(_ATOM + "summary") or "")
        published = _squash(entry.findtext(_ATOM + "published") or "")
        authors = [
            _squash(a.findtext(_ATOM + "name") or "")
            for a in entry.findall(_ATOM + "author")
        ]
        authors = [a for a in authors if a]
        categories = [c.get("term", "") for c in entry.findall(_ATOM + "category") if c.get("term")]
        pdf_url = ""
        abs_url = f"https://arxiv.org/abs/{aid}" if aid else ""
        for link in entry.findall(_ATOM + "link"):
            href = link.get("href") or ""
            if link.get("title") == "pdf" or link.get("type") == "application/pdf":
                pdf_url = href.replace("http://", "https://")
            elif link.get("rel") == "alternate":
                abs_url = href.replace("http://", "https://")
        primary = entry.find(_ARXIV + "primary_category")
        out.append(
            {
                "source": "arxiv",
                "id": aid,
                "title": title,
                "authors": authors,
                "year": published[:4],
                "published": published,
                "abstract": summary,
                "url": abs_url,
                "pdf_url": pdf_url,
                "categories": categories,
                "primary_category": primary.get("term", "") if primary is not None else "",
            }
        )
    return out


def parse_s2_response(data) -> list[dict]:
    """解析 Semantic Scholar Graph API /paper/search 返回。"""
    if not isinstance(data, dict):
        return []
    out: list[dict] = []
    for p in data.get("data") or []:
        if not isinstance(p, dict):
            continue
        ext = p.get("externalIds") or {}
        aid = str(ext.get("ArXiv") or "")
        if aid:
            aid = extract_arxiv_id(aid) or aid
        pdf = (p.get("openAccessPdf") or {}).get("url") or ""
        out.append(
            {
                "source": "s2",
                "id": aid,
                "s2_id": p.get("paperId") or "",
                "title": _squash(p.get("title") or ""),
                "authors": [a.get("name", "") for a in (p.get("authors") or []) if isinstance(a, dict) and a.get("name")],
                "year": str(p.get("year") or ""),
                "abstract": _squash(p.get("abstract") or ""),
                "url": p.get("url") or (f"https://arxiv.org/abs/{aid}" if aid else ""),
                "pdf_url": pdf,
                "venue": p.get("venue") or "",
                "citations": p.get("citationCount") or 0,
            }
        )
    return out


# ---------------------------------------------------------------- 纯函数：LaTeX 源解包与解析


def _decode_tex(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace")


def unpack_tex_source(raw: bytes) -> dict[str, str]:
    """把 arXiv e-print 原始字节解成 {tex 文件名: 内容}。

    支持：tar（含 gz/bz2/xz 压缩）、单个 gzip 压缩的 .tex、未压缩 tex。
    遇到 PDF 抛 PaperSourceError。
    """
    if not raw:
        raise PaperSourceError("论文源为空")
    if raw[:5] == b"%PDF-":
        raise PaperSourceError("该论文只提供 PDF（没有 LaTeX 源），暂不支持 PDF 解析；可改用 paper_search 看摘要。")

    # 1) tar 包（arXiv 多文件源）
    try:
        tf = tarfile.open(fileobj=io.BytesIO(raw), mode="r:*")
    except (tarfile.TarError, EOFError, OSError):
        tf = None
    if tf is not None:
        files: dict[str, str] = {}
        total = 0
        try:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                name = member.name.lstrip("./")
                if name.startswith("/") or ".." in Path(name).parts:
                    continue
                low = name.lower()
                if not low.endswith((".tex", ".ltx")):
                    continue
                if member.size > MAX_SOURCE_BYTES or total + member.size > MAX_SOURCE_BYTES:
                    continue
                fh = tf.extractfile(member)
                if fh is None:
                    continue
                data = fh.read()
                files[name] = _decode_tex(data)
                total += len(data)
                if len(files) >= MAX_SOURCE_FILES:
                    break
        finally:
            tf.close()
        if files:
            return files

    # 2) 单个 gzip 文件（arXiv 单文件源）
    if raw[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(raw)
        except OSError as exc:
            raise PaperSourceError(f"gzip 解压失败：{exc}") from None
        if data[:5] == b"%PDF-":
            raise PaperSourceError("该论文只提供 PDF（没有 LaTeX 源），暂不支持 PDF 解析。")
        if len(data) > MAX_SOURCE_BYTES:
            data = data[:MAX_SOURCE_BYTES]
        return {"main.tex": _decode_tex(data)}

    # 3) 纯文本 tex
    return {"main.tex": _decode_tex(raw[:MAX_SOURCE_BYTES])}


def pick_main_tex(files: dict[str, str]) -> str:
    """挑选主 tex 文件：含 \\documentclass 者优先，其次含 \\begin{document}，最后取最大者。"""
    if not files:
        return ""
    for key in ("\documentclass", "\begin{document}"):
        hits = [n for n, t in files.items() if key in t]
        if hits:
            return max(hits, key=lambda n: len(files[n]))
    return max(files, key=lambda n: len(files[n]))


def strip_latex_comments(text: str) -> str:
    """去掉 LaTeX 行注释（未转义的 %）。"""
    return re.sub(r"(?<!\\)%.*", "", text)


_NEWTHEOREM_RE = re.compile(r"\\newtheorem\*?\s*\{([A-Za-z@]+)\}\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")


def parse_newtheorems(text: str) -> dict[str, str]:
    """解析 \\newtheorem{env}{Display}，返回 {env: Display}。"""
    out: dict[str, str] = {}
    for m in _NEWTHEOREM_RE.finditer(text):
        out[m.group(1)] = _squash(m.group(2))
    return out


def _latex_plain(s: str) -> str:
    """把定理陈述轻度清理成可读纯文本（保留数学记号，不追求可编译）。"""
    s = re.sub(r"\\label\{[^}]*\}", " ", s)
    s = re.sub(r"\\index\{[^}]*\}", " ", s)
    s = re.sub(r"\\(?:eq|auto|c|C)?ref\{([^}]*)\}", r"(\1)", s)
    s = re.sub(r"\\cite[a-zA-Z]*\s*(?:\[[^\]]*\])?\{[^}]*\}", "[cite]", s)
    s = re.sub(r"\\(?:begin|end)\{[^}]*\}(?:\[[^\]]*\])?", " ", s)
    s = re.sub(r"\\(?:emph|textbf|textit|textrm|textsf|texttt|text|mathrm|mathbf|mathit|mathcal|mathbb|operatorname)\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\(?:normalfont|itshape|bfseries|rmfamily|sffamily|ttfamily|small|footnotesize|large|Large)\b", "", s)
    s = re.sub(r"\\(?:left|right|big|Big|bigg|Bigg)\b", "", s)
    s = re.sub(r"\\item\b(?:\[[^\]]*\])?", "- ", s)
    s = s.replace("~", " ").replace("\\,", " ").replace("\\;", " ").replace("\\:", " ").replace("\\!", "")
    s = re.sub(r"\\par\b", " ", s)
    # 去掉只包住纯文本的分组花括号（如 {\normalfont (Name) } 去命令后残留的 { ... }）；
    # 前面紧跟字母 / } / ^ / _ 的花括号是命令参数或上下标，不能拆（如 \frac{x}）
    for _ in range(2):
        s = re.sub(r"(?<![A-Za-z}^_])\{\s*([^{}$\\]*?)\s*\}", r"\1", s)
    return _squash(s)


def extract_theorems(tex_text: str, env_map: dict[str, str] | None = None) -> list[dict]:
    """从 LaTeX 源中按出现顺序抽取定理类环境。

    返回 [{env, kind, title, label, line, statement}]；statement 为轻度清理后的文本。
    """
    text = strip_latex_comments(tex_text)
    envs = dict(DEFAULT_THEOREM_ENVS)
    envs.update(parse_newtheorems(text))
    if env_map:
        envs.update(env_map)
    names = sorted(envs, key=len, reverse=True)
    begin_re = re.compile(r"\\begin\{(" + "|".join(re.escape(n) for n in names) + r")\}")
    out: list[dict] = []
    pos = 0
    while True:
        m = begin_re.search(text, pos)
        if not m:
            break
        env = m.group(1)
        end_tag = "\\end{" + env + "}"
        end = text.find(end_tag, m.end())
        if end < 0:
            pos = m.end()
            continue
        body = text[m.end():end]
        pos = end + len(end_tag)
        title = ""
        mt = re.match(r"\s*\[([^\]]*)\]", body)
        if mt:
            title = _squash(mt.group(1))
            body = body[mt.end():]
        label_m = re.search(r"\\label\{([^}]*)\}", body)
        statement = _latex_plain(body)
        if not title:
            # 有些论文把定理名写成 {\normalfont (Name) } 放在开头：识别为标题并从陈述中剥离
            mh = re.match(r"^\(([^()$]{2,80})\)\s+(.+)$", statement)
            if mh and len(mh.group(1).split()) <= 10:
                title, statement = _squash(mh.group(1)), mh.group(2)
        if len(statement) > MAX_STATEMENT_CHARS:
            statement = statement[: MAX_STATEMENT_CHARS - 1] + "…"
        out.append(
            {
                "env": env,
                "kind": envs[env],
                "title": title,
                "label": label_m.group(1) if label_m else "",
                "line": text.count("\n", 0, m.start()) + 1,
                "statement": statement,
            }
        )
    return out


# ---------------------------------------------------------------- 在线访问


def _arxiv_search(query: str, max_results: int, timeout: int = 40) -> list[dict]:
    q = str(query).strip()
    aid = extract_arxiv_id(q)
    if aid:
        params = {"id_list": aid, "max_results": max_results}
    else:
        sq = q
        if not re.search(r"\b(?:ti|au|abs|all|cat|co|jr|rn|id):", q):
            sq = f'all:"{q}"' if " " in q else f"all:{q}"
        params = {"search_query": sq, "start": 0, "max_results": max_results, "sortBy": "relevance"}
    url = ARXIV_API + ("&" if "?" in ARXIV_API else "?") + urllib.parse.urlencode(params)
    _, _, raw = _http(url, headers={"Accept": "application/atom+xml"}, timeout=timeout)
    return parse_arxiv_feed(raw.decode("utf-8", errors="replace"))[:max_results]


def _s2_search(query: str, max_results: int, timeout: int = 25) -> list[dict]:
    params = {
        "query": query,
        "limit": max_results,
        "fields": "title,authors,year,abstract,externalIds,openAccessPdf,venue,citationCount,url",
    }
    headers = {"Accept": "application/json"}
    key = os.environ.get("SEMANTIC_SCHOLAR_API_KEY")
    if key:
        headers["x-api-key"] = key
    url = S2_API + ("&" if "?" in S2_API else "?") + urllib.parse.urlencode(params)
    _, _, raw = _http(url, headers=headers, timeout=timeout)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    if isinstance(data, dict) and data.get("code") == "429":
        raise PaperSourceError("Semantic Scholar 限流（HTTP 429）")
    return parse_s2_response(data)[:max_results]


def _arxiv_meta(aid: str, timeout: int = 30) -> dict | None:
    """按 arXiv id 取单篇元数据（失败返回 None，由调用方降级）。"""
    try:
        params = {"id_list": aid, "max_results": 1}
        url = ARXIV_API + ("&" if "?" in ARXIV_API else "?") + urllib.parse.urlencode(params)
        _, _, raw = _http(url, headers={"Accept": "application/atom+xml"}, timeout=timeout)
        entries = parse_arxiv_feed(raw.decode("utf-8", errors="replace"))
        return entries[0] if entries else None
    except Exception:  # noqa: BLE001 - 元数据缺失不阻断定理抽取
        return None


def _arxiv_eprint(aid: str, timeout: int = 90) -> bytes:
    url = ARXIV_EPRINT.rstrip("/") + "/" + aid
    _, _, raw = _http(url, timeout=timeout)
    return raw


# ---------------------------------------------------------------- 工具入口


def _trunc(text: str, limit: int) -> str:
    s = _squash(text)
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _format_entry(i: int, r: dict, source: str) -> str:
    lines = [f"{i}. {r.get('title') or '（无标题）'}"]
    bits: list[str] = []
    if source == "arxiv":
        if r.get("id"):
            bits.append(f"arXiv:{r['id']}")
        if r.get("year"):
            bits.append(str(r["year"]))
        if r.get("authors"):
            bits.append("作者 " + ", ".join(r["authors"][:5]) + (" 等" if len(r["authors"]) > 5 else ""))
        if r.get("primary_category"):
            bits.append(r["primary_category"])
    else:
        if r.get("id"):
            bits.append(f"arXiv:{r['id']}")
        if r.get("year"):
            bits.append(str(r["year"]))
        if r.get("venue"):
            bits.append(r["venue"])
        if r.get("authors"):
            bits.append("作者 " + ", ".join(r["authors"][:5]) + (" 等" if len(r["authors"]) > 5 else ""))
        if r.get("citations"):
            bits.append(f"被引 {r['citations']}")
    if bits:
        lines.append("   " + " · ".join(bits))
    if r.get("url"):
        lines.append("   " + r["url"])
    if r.get("abstract"):
        lines.append("   摘要：" + _trunc(r["abstract"], 420))
    return "\n".join(lines)


def paper_search(ctx: ToolContext, query: str, source: str = "auto", max_results: int = 5) -> str:
    q = str(query).strip()
    if not q:
        return "错误：query 不能为空。"
    src = str(source or "auto").strip().lower()
    if src not in ("auto", "arxiv", "s2"):
        return "错误：source 只能是 auto / arxiv / s2。"
    try:
        limit = max(1, min(int(max_results or 5), 15))
    except (TypeError, ValueError):
        limit = 5

    order = ["arxiv", "s2"] if src == "auto" else [src]
    errors: list[str] = []
    for backend in order:
        try:
            results = _arxiv_search(q, limit) if backend == "arxiv" else _s2_search(q, limit)
        except Exception as exc:  # noqa: BLE001 - 在线检索失败逐级降级
            errors.append(f"{backend}: {type(exc).__name__}: {str(exc)[:140]}")
            continue
        if not results:
            errors.append(f"{backend}: 无结果")
            continue
        label = "arXiv" if backend == "arxiv" else "Semantic Scholar"
        lines = [f"paper_search「{q}」来源 {label}（{len(results)} 条）"]
        for i, r in enumerate(results, 1):
            lines.append(_format_entry(i, r, backend))
        return "\n".join(lines)
    return f"paper_search「{q}」未取得结果：" + "；".join(errors)


def paper_theorems(
    ctx: ToolContext,
    target: str,
    match_mathlib: bool = False,
    max_items: int = 20,
    save_tex: str = "",
) -> str:
    raw_target = str(target).strip()
    if not raw_target:
        return "错误：target 不能为空（arXiv id / arxiv.org 链接 / 本地 .tex 路径）。"
    try:
        limit = max(1, min(int(max_items or 20), 100))
    except (TypeError, ValueError):
        limit = 20

    meta: dict | None = None
    header = ""
    local = _resolve(ctx, raw_target)
    if local.is_file():
        text = local.read_text(encoding="utf-8", errors="replace")
        files = {local.name: text}
        header = f"本地文件 {local.name}（{len(text)} 字符）"
    else:
        aid = extract_arxiv_id(raw_target)
        if not aid:
            return "错误：target 既不是本地存在的文件，也不是可识别的 arXiv id 或 arxiv.org 链接。"
        meta = _arxiv_meta(aid)
        try:
            raw = _arxiv_eprint(aid)
        except Exception as exc:  # noqa: BLE001
            return f"论文 {aid} 的 LaTeX 源下载失败：{type(exc).__name__}: {str(exc)[:160]}"
        try:
            files = unpack_tex_source(raw)
        except PaperSourceError as exc:
            return f"论文 {aid}：{exc}"
        main = pick_main_tex(files)
        header = f"论文 {aid}（LaTeX 源：主文件 {main}，共 {len(files)} 个 tex 文件）"
        if meta:
            head_bits = [meta.get("title") or ""]
            if meta.get("year"):
                head_bits.append(str(meta["year"]))
            if meta.get("authors"):
                head_bits.append(", ".join(meta["authors"][:5]) + (" 等" if len(meta["authors"]) > 5 else ""))
            header = f"论文 {aid}：{' · '.join(b for b in head_bits if b)}\n{header}"

    # 合并所有 tex 文本（主文件在前），用于抽取定理
    main = pick_main_tex(files)
    ordered = [main] + [n for n in sorted(files) if n != main]
    combined = "\n\n".join(files[n] for n in ordered)
    theorems = extract_theorems(combined)

    out: list[str] = [header]
    if save_tex:
        dest = _resolve(ctx, save_tex)
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(combined, encoding="utf-8")
            out.append(f"LaTeX 源已保存：{dest}")
        except OSError as exc:
            out.append(f"LaTeX 源保存失败：{exc}")
    if not theorems:
        out.append("未抽取到定理类环境（源码中可能使用自定义环境名或仅提供 PDF）。")
        return "\n".join(out)

    counts = Counter(t["kind"] for t in theorems)
    summary = "，".join(f"{k} {v}" for k, v in counts.most_common())
    out.append(f"定理类环境共 {len(theorems)} 条（{summary}）：")
    shown = theorems[:limit]
    for i, t in enumerate(shown, 1):
        title = f"「{t['title']}」" if t.get("title") else ""
        label = f" [{t['label']}]" if t.get("label") else ""
        out.append(f"{i}. [{t['env']}→{t['kind']}]{title}{label} 第 {t['line']} 行")
        out.append(f"   {t['statement'] or '（空）'}")
    if len(theorems) > limit:
        out.append(f"…（另有 {len(theorems) - limit} 条未列出，可增大 max_items）")

    if match_mathlib:
        out.append("--- Mathlib 候选（LeanSearch） ---")
        for i, t in enumerate(theorems[:MATHLIB_MATCH_LIMIT], 1):
            q = _trunc(t["statement"], 320)
            if not q:
                continue
            try:
                hits = _leansearch(q, 3)
            except Exception as exc:  # noqa: BLE001 - 在线匹配失败降级
                out.append(f"{i}. [{t['kind']}] LeanSearch 失败：{type(exc).__name__}: {str(exc)[:100]}")
                continue
            if not hits:
                out.append(f"{i}. [{t['kind']}] LeanSearch 无命中")
                continue
            names = "；".join(
                f"{h['name']}" + (f" ⊢ {_trunc(h['type'], 120)}" if h.get("type") else "") for h in hits
            )
            out.append(f"{i}. [{t['kind']}] {names}")
        if len(theorems) > MATHLIB_MATCH_LIMIT:
            out.append(f"（仅对前 {MATHLIB_MATCH_LIMIT} 条做了在线匹配；其余可用 lean_search 单独查）")
    else:
        out.append("提示：需要定位所需 Mathlib 概念时，传 match_mathlib=true，或对定理陈述调用 lean_search。")
    return "\n".join(out)


PAPER_TOOLS: list[Tool] = [
    Tool(
        name="paper_search",
        description=(
            "检索学术论文：arXiv（主，按关键词或 arXiv id，返回标题 / 作者 / 年份 / 链接 / 摘要）"
            "与 Semantic Scholar（可选，支持 SEMANTIC_SCHOLAR_API_KEY）。source=auto 先 arXiv，未果再降级。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索词（自然语言或 ti:/au:/cat: 等 arXiv 字段语法），或 arXiv id"},
                "source": {"type": "string", "enum": ["auto", "arxiv", "s2"], "description": "检索来源，默认 auto"},
                "max_results": {"type": "integer", "description": "返回条数，默认 5，上限 15"},
            },
            "required": ["query"],
        },
        handler=paper_search,
    ),
    Tool(
        name="paper_theorems",
        description=(
            "从论文抽取可形式化的定理清单：target 为 arXiv id / arxiv.org 链接（自动下载 LaTeX e-print 源，仅支持有 LaTeX 源的论文）"
            "或本地 .tex 文件。返回定理类环境（theorem / lemma / definition / corollary 等）的序号、标题、label、行号与陈述。"
            "match_mathlib=true 时用 LeanSearch 为每条定理找候选 Mathlib 声明；save_tex 可把合并后的源码存到本地。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "arXiv id（如 1510.03465）、arxiv.org 链接，或本地 .tex 文件路径"},
                "match_mathlib": {"type": "boolean", "description": "是否为定理在线匹配候选 Mathlib 声明，默认 false"},
                "max_items": {"type": "integer", "description": "最多列出多少条定理，默认 20，上限 100"},
                "save_tex": {"type": "string", "description": "可选：把合并后的 LaTeX 源保存到该路径"},
            },
            "required": ["target"],
        },
        handler=paper_theorems,
    ),
]
