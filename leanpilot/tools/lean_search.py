"""定理检索工具 lean_search：本地 Lean 源码 + LeanSearch（语义）+ Loogle（按类型/名称）。

后端：
- local      ：扫描项目目录（及可选 Mathlib 源码目录）中的 .lean 声明，按名称 / 关键词匹配，离线可用
- leansearch ：POST https://leansearch.net/search，自然语言检索 Mathlib 定理
- loogle     ：GET  https://loogle.lean-lang.org/json?query=...，按名称或类型签名检索
- auto       ：先 local；未命中再依次尝试 leansearch、loogle
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
from pathlib import Path

from . import Tool, ToolContext
from .web import _http

LEANSEARCH_URL = os.environ.get("LEANPILOT_LEANSEARCH_URL", "https://leansearch.net/search")
LOOGLE_URL = os.environ.get("LEANPILOT_LOOGLE_URL", "https://loogle.lean-lang.org/json")

MAX_SIG_CHARS = 240
LOCAL_BUDGET_SECONDS = 6.0
LOCAL_MAX_FILE_BYTES = 2_000_000
LOCAL_SKIP_DIRS = {".lake", ".git", ".elan", "build", "__pycache__", "node_modules", ".idea", ".vscode"}

_DECL_RE = re.compile(
    r"^\s*(?:@\[[^\]]*\]\s*)*"
    r"(?:(?:private|protected|noncomputable|nonrec|partial|unsafe|scoped|local)\s+)*"
    r"(theorem|lemma|def|abbrev|structure|class|inductive|instance|axiom|opaque)\s+"
    r"([A-Za-z_\u00a0-\uffff][\w'₀-₉.\u00a0-\uffff]*)"
)
_SIG_END_RE = re.compile(r":=|\bwhere\b|\bbyd\b|\n\s*\n")


# ---------------------------------------------------------------- 纯函数（可单测）


def iter_declarations(text: str) -> list[dict]:
    """从 Lean 源码中抽取声明：kind / name / signature。"""
    out: list[dict] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        m = _DECL_RE.match(line)
        if not m:
            continue
        kind, name = m.group(1), m.group(2)
        if kind == "instance" and not name:
            continue
        tail = line[m.end():]
        sig = tail
        if not _SIG_END_RE.search(tail):
            # 续读后续最多 4 行，直到签名结束
            lines = text.splitlines()
            parts = [line]
            for nxt in lines[lineno:lineno + 4]:
                if not nxt.strip():
                    break
                parts.append(nxt)
                if _SIG_END_RE.search(nxt):
                    break
            full = "\n".join(parts)
            m2 = _DECL_RE.match(full.splitlines()[0])
            if m2:
                sig = full[m2.end():]
        cut = _SIG_END_RE.search(sig)
        if cut:
            sig = sig[: cut.start()]
        sig = " ".join(sig.split())
        if len(sig) > MAX_SIG_CHARS:
            sig = sig[: MAX_SIG_CHARS - 1] + "…"
        out.append({"kind": kind, "name": name, "signature": sig, "line": lineno})
    return out


def _keyword_tokens(query: str) -> list[str]:
    return [t for t in re.split(r"[\s,]+", query.strip()) if t]


def _match_score(decl: dict, query: str) -> int:
    name = decl["name"]
    sig = decl["signature"]
    tokens = _keyword_tokens(query)
    if len(tokens) == 1:
        q = tokens[0]
        if name == q:
            return 100
        if name.endswith("." + q):
            return 90
        if q in name:
            return 70
        if q in sig:
            return 50
    hay = (name + " " + sig).lower()
    hit = sum(1 for t in tokens if t.lower() in hay)
    if not hit:
        return 0
    return 10 * hit + (5 if all(t.lower() in hay for t in tokens) else 0)


def local_search(query: str, roots: list[Path], limit: int = 8, budget: float = LOCAL_BUDGET_SECONDS) -> dict:
    """在给定根目录下的 .lean 文件中按名称 / 关键词检索声明。"""
    deadline = time.monotonic() + budget
    hits: list[dict] = []
    scanned_files = 0
    scanned_decls = 0
    truncated = False
    for root in roots:
        if not root.exists():
            continue
        files = [root] if root.is_file() else sorted(root.rglob("*.lean"))
        for f in files:
            if any(part in LOCAL_SKIP_DIRS for part in f.parts):
                continue
            if time.monotonic() >= deadline:
                truncated = True
                break
            try:
                if f.stat().st_size > LOCAL_MAX_FILE_BYTES:
                    continue
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            scanned_files += 1
            for decl in iter_declarations(text):
                scanned_decls += 1
                score = _match_score(decl, query)
                if score <= 0:
                    continue
                hits.append({**decl, "path": str(f), "score": score})
        if truncated:
            break
    hits.sort(key=lambda d: (-d["score"], len(d["name"]), d["name"]))
    return {
        "hits": hits[:limit],
        "scanned_files": scanned_files,
        "scanned_decls": scanned_decls,
        "truncated": truncated,
    }


def parse_leansearch(data) -> list[dict]:
    """解析 LeanSearch 新接口返回：[[{result: {...}, distance: float}, ...]]。"""
    items: list = []
    if isinstance(data, list):
        for block in data:
            if isinstance(block, list):
                items.extend(block)
            elif isinstance(block, dict):
                items.append(block)
    out: list[dict] = []
    for item in items:
        r = item.get("result") if isinstance(item, dict) else None
        if not isinstance(r, dict):
            continue
        name = ".".join(r.get("name") or []) if isinstance(r.get("name"), list) else str(r.get("name") or "")
        module = ".".join(r.get("module_name") or []) if isinstance(r.get("module_name"), list) else ""
        out.append(
            {
                "name": name,
                "kind": r.get("kind") or "",
                "type": r.get("type") or r.get("signature") or "",
                "module": module,
                "doc": r.get("informal_name") or r.get("docstring") or "",
                "description": r.get("informal_description") or "",
            }
        )
    return out


def parse_loogle(data) -> list[dict]:
    """解析 Loogle /json 返回：{"count": n, "hits": [{name, type, module, doc}]}。"""
    if not isinstance(data, dict) or "hits" not in data:
        raise ValueError("Loogle 返回缺少 hits 字段（服务异常或索引未就绪）")
    out: list[dict] = []
    for h in data.get("hits") or []:
        if not isinstance(h, dict):
            continue
        out.append(
            {
                "name": h.get("name") or "",
                "kind": h.get("kind") or "",
                "type": h.get("type") or "",
                "module": h.get("module") or "",
                "doc": h.get("doc") or "",
            }
        )
    return out


# ---------------------------------------------------------------- 在线后端


def _leansearch(query: str, num_results: int, timeout: int = 30) -> list[dict]:
    body = json.dumps({"query": [query], "num_results": num_results}).encode("utf-8")
    _, _, raw = _http(
        LEANSEARCH_URL,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        timeout=timeout,
    )
    data = json.loads(raw.decode("utf-8", errors="replace"))
    return parse_leansearch(data)[:num_results]


def _loogle(query: str, num_results: int, timeout: int = 30) -> list[dict]:
    url = LOOGLE_URL + ("&" if "?" in LOOGLE_URL else "?") + urllib.parse.urlencode({"query": query})
    _, _, raw = _http(url, headers={"Accept": "application/json"}, timeout=timeout)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    return parse_loogle(data)[:num_results]


# ---------------------------------------------------------------- 格式化


def _trunc(text: str, limit: int) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _format_hits(query: str, source_label: str, hits: list[dict], extra: str = "") -> str:
    head = f"lean_search「{query}」来源 {source_label}（{len(hits)} 条）" + (f" {extra}" if extra else "")
    lines = [head]
    for i, h in enumerate(hits, 1):
        kind = f" [{h['kind']}]" if h.get("kind") else ""
        lines.append(f"{i}. {h['name']}{kind}")
        if h.get("type"):
            lines.append(f"   ⊢ {_trunc(h['type'], 400)}")
        if h.get("module"):
            lines.append(f"   模块 {h['module']}")
        if h.get("doc"):
            lines.append(f"   文档 {_trunc(h['doc'], 200)}")
        if h.get("path"):
            lines.append(f"   位置 {h['path']}:{h.get('line', 0)}")
    return "\n".join(lines)


def _local_roots(ctx: ToolContext, path: str) -> list[Path]:
    roots: list[Path] = []
    if path:
        p = Path(path)
        if not p.is_absolute():
            p = ctx.cwd / p
        roots.append(p)
    else:
        roots.append(ctx.cwd)
    env_root = os.environ.get("LEANPILOT_MATHLIB_PATH")
    candidates = [Path(env_root)] if env_root else []
    candidates.append(ctx.cwd / ".lake" / "packages" / "mathlib" / "Mathlib")
    for cand in candidates:
        if cand.exists() and cand not in roots:
            roots.append(cand)
    return roots


# ---------------------------------------------------------------- 工具入口


def lean_search(ctx: ToolContext, query: str, source: str = "auto", num_results: int = 8, path: str = "") -> str:
    q = str(query).strip()
    if not q:
        return "错误：query 不能为空。"
    src = str(source or "auto").strip().lower()
    if src not in ("auto", "local", "leansearch", "loogle"):
        return "错误：source 只能是 auto / local / leansearch / loogle。"
    try:
        limit = max(1, min(int(num_results or 8), 20))
    except (TypeError, ValueError):
        limit = 8

    def run_local() -> str:
        roots = _local_roots(ctx, path)
        res = local_search(q, roots, limit=limit)
        shown = []
        for h in res["hits"]:
            try:
                rel = str(Path(h["path"]).relative_to(ctx.cwd))
            except ValueError:
                rel = h["path"]
            shown.append({**h, "path": rel})
        extra = f"（扫描 {res['scanned_files']} 个文件、{res['scanned_decls']} 个声明" + ("；超时截断" if res["truncated"] else "") + "）"
        if not shown:
            return f"lean_search「{q}」来源 本地源码：未命中。" + extra
        return _format_hits(q, "本地源码", shown, extra)

    if src == "local":
        return run_local()

    errors: list[str] = []
    if src in ("auto", "local"):
        out = run_local()
        if "未命中" not in out:
            return out
        if src == "auto":
            errors.append("本地未命中")

    if src in ("auto", "leansearch", "loogle"):
        order = ["leansearch", "loogle"] if src == "auto" else [src]
        for backend in order:
            try:
                hits = _leansearch(q, limit) if backend == "leansearch" else _loogle(q, limit)
            except Exception as exc:  # noqa: BLE001 - 在线检索失败逐级降级
                errors.append(f"{backend}: {type(exc).__name__}: {str(exc)[:120]}")
                continue
            if not hits:
                errors.append(f"{backend}: 无结果")
                continue
            return _format_hits(q, "LeanSearch" if backend == "leansearch" else "Loogle", hits)
    return f"lean_search「{q}」未取得结果：" + "；".join(errors)


LEAN_SEARCH_TOOLS: list[Tool] = [
    Tool(
        name="lean_search",
        description=(
            "检索 Lean 定理：本地项目源码 + LeanSearch 语义检索（自然语言描述数学事实）+ Loogle（按名称或类型签名）。"
            "source=auto 先查本地，未命中再查在线；source=local / leansearch / loogle 可指定单一后端。"
            "找「该用哪个定理」先用 lean_search，再 web_search 补文档。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "自然语言描述（LeanSearch），或名称 / 类型签名片段（Loogle、本地）"},
                "source": {"type": "string", "enum": ["auto", "local", "leansearch", "loogle"], "description": "检索后端，默认 auto"},
                "num_results": {"type": "integer", "description": "返回条数，默认 8，上限 20"},
                "path": {"type": "string", "description": "仅 source=local 时使用：限定检索目录或文件（默认当前目录及自动发现的 Mathlib 源码）"},
            },
            "required": ["query"],
        },
        handler=lean_search,
    ),
]
