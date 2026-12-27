"""独立验证门 lean_verify：不依赖智能体自述，直接对 Lean 源码与编译器输出做验收。

检查四项：
1. sorry 门：未指定 names（整文件验收）时全文件不得有 sorry；指定 names 时目标定理不得依赖 sorryAx。
2. 自定义 axiom 门：文件内不得有 axiom 声明。
3. 公理门：对每个目标定理执行 `#print axioms`，依赖公理须为 {propext, Classical.choice, Quot.sound} 的子集。
4. 陈述逐字比对：传 blueprint 时，按 lean_name 与蓝图节点比对类型签名（仅折叠空白）。
"""

from __future__ import annotations

import re

from ..lean_lsp import find_lean_tool, has_lakefile
from . import Tool, ToolContext
from .blueprint import BlueprintError, load_blueprint
from .fs import _resolve
from .lean import _run
from .lean_search import iter_declarations

ALLOWED_AXIOMS = frozenset({"propext", "Classical.choice", "Quot.sound"})
TARGET_KINDS = ("theorem", "lemma")

_SORRY_RE = re.compile(r"\bsorry\b")
_AXIOM_DECL_RE = re.compile(
    r"^\s*(?:@\[[^\]]*\]\s*)*"
    r"(?:(?:private|protected|noncomputable|unsafe)\s+)*"
    r"axiom\s+([A-Za-z_\u00a0-\uffff][\w'₀-₉.\u00a0-\uffff]*)"
)
_AX_NONE_RE = re.compile(r"'([^'\n]+)' does not depend on any axioms")
_AX_SOME_RE = re.compile(r"'([^'\n]+)' depends on axioms: \[([^\]]*)\]")
_ERROR_LINE_RE = re.compile(r":\d+:\d+:\s*error")


# ---------------------------------------------------------------- 纯函数


def strip_lean_comments(text: str) -> str:
    """去掉 Lean 注释与字符串内容（-- 行注释、可嵌套 /- -/ 块注释、字符串内部），保留换行，行号不变。

    注释与字符串里的 sorry / axiom 字样不算代码，避免误报。
    """
    out: list[str] = []
    i, n = 0, len(text)
    depth = 0
    in_str = False
    while i < n:
        c = text[i]
        if depth:
            if text.startswith("/-", i):
                depth += 1
                out.append("  ")
                i += 2
            elif text.startswith("-/", i):
                depth -= 1
                out.append("  ")
                i += 2
            else:
                out.append("\n" if c == "\n" else " ")
                i += 1
            continue
        if in_str:
            if c == "\\" and i + 1 < n:
                out.append(" " if text[i + 1] != "\n" else "  ")
                out.append("\n" if text[i + 1] == "\n" else " ")
                i += 2
                continue
            if c == '"':
                in_str = False
                out.append(c)
                i += 1
                continue
            out.append("\n" if c == "\n" else " ")
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
            continue
        if text.startswith("--", i):
            j = text.find("\n", i)
            if j == -1:
                j = n
            out.append(" " * (j - i))
            i = j
            continue
        if text.startswith("/-", i):
            depth = 1
            out.append("  ")
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def find_sorry_lines(code: str) -> list[int]:
    """在已去注释的源码中找 sorry 所在行号（1 起始）。"""
    return [i for i, line in enumerate(code.splitlines(), 1) if _SORRY_RE.search(line)]


def find_axiom_decls(code: str) -> list[tuple[int, str]]:
    """找源码中的 axiom 声明，返回 (行号, 名称)。"""
    out: list[tuple[int, str]] = []
    for i, line in enumerate(code.splitlines(), 1):
        m = _AXIOM_DECL_RE.match(line)
        if m:
            out.append((i, m.group(1)))
    return out


def parse_axioms_output(output: str) -> dict[str, list[str]]:
    """解析 `#print axioms` 的输出：声明名 → 依赖公理列表（无公理为空列表）。"""
    found: dict[str, list[str]] = {}
    for line in output.splitlines():
        m = _AX_NONE_RE.search(line)
        if m:
            found[m.group(1)] = []
            continue
        m = _AX_SOME_RE.search(line)
        if m:
            items = [s.strip() for s in m.group(2).split(",") if s.strip()]
            found[m.group(1)] = items
    return found


def normalize_statement(text: str) -> str:
    """陈述比对规范化：仅折叠空白（逐字比对，不改变符号与顺序）。"""
    return " ".join(str(text or "").split())


def names_match(a: str, b: str) -> bool:
    """声明名匹配：全名相同，或短名（最后一段）相同（源码里常有 namespace 限定）。"""
    a, b = str(a or "").strip(), str(b or "").strip()
    return bool(a and b) and (a == b or a.rsplit(".", 1)[-1] == b.rsplit(".", 1)[-1])


def find_decl(decls: list[dict], name: str) -> dict | None:
    for d in decls:
        if d.get("full_name", d["name"]) == name:
            return d
    short = name.rsplit(".", 1)[-1]
    for d in decls:
        if d["name"] == short:
            return d
    return None


_NS_RE = re.compile(r"^\s*namespace\s+(\S+)")
_SEC_RE = re.compile(r"^\s*section\b")
_END_RE = re.compile(r"^\s*end(?:\s+(\S+))?\s*$")


def collect_declarations(text: str) -> list[dict]:
    """在 iter_declarations 基础上跟踪 namespace / section，补全限定名 full_name。"""
    decls = iter_declarations(text)
    by_line = {d["line"]: d for d in decls}
    code = strip_lean_comments(text)
    stack: list[str] = []
    out: list[dict] = []
    for lineno, line in enumerate(code.splitlines(), 1):
        m = _NS_RE.match(line)
        if m:
            stack.append(m.group(1))
            continue
        if _SEC_RE.match(line):
            stack.append("")
            continue
        m = _END_RE.match(line)
        if m:
            name = m.group(1) or ""
            if name:
                while stack and stack[-1] != name and not stack[-1].endswith("." + name):
                    stack.pop()
                if stack:
                    stack.pop()
            elif stack:
                stack.pop()
            continue
        d = by_line.get(lineno)
        if d is not None:
            prefix = ".".join(x for x in stack if x)
            item = dict(d)
            item["full_name"] = f"{prefix}.{d['name']}" if prefix else d["name"]
            out.append(item)
    # 兜底：正则未识别到作用域时也保留全部声明
    if len(out) != len(decls):
        seen = {d["line"] for d in out}
        for d in decls:
            if d["line"] not in seen:
                item = dict(d)
                item["full_name"] = d["name"]
                out.append(item)
        out.sort(key=lambda x: x["line"])
    return out


def _split_names(names) -> list[str]:
    if isinstance(names, (list, tuple)):
        items = [str(v) for v in names]
    else:
        items = re.split(r"[\s,，;；]+", str(names or "").strip())
    out: list[str] = []
    for it in items:
        it = it.strip()
        if it and it not in out:
            out.append(it)
    return out


def _clip(text, limit: int = 160) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


# ---------------------------------------------------------------- 工具入口


def lean_verify(
    ctx: ToolContext,
    path: str = "",
    names: str = "",
    blueprint: str = "",
    timeout: int = 180,
) -> str:
    if not str(path or "").strip():
        return _verify_project(ctx, blueprint, timeout)
    p = _resolve(ctx, path)
    if not p.exists():
        return f"错误：文件不存在：{p}"
    if p.suffix != ".lean":
        return f"错误：lean_verify 只接受 .lean 文件：{p.name}"

    try:
        timeout = max(10, min(int(timeout or 180), 1200))
    except (TypeError, ValueError):
        timeout = 180

    text = p.read_text(encoding="utf-8")
    code = strip_lean_comments(text)
    scope_explicit = bool(names and str(names).strip())

    sorry_lines = find_sorry_lines(code)
    axiom_decls = find_axiom_decls(code)

    decls = collect_declarations(text)
    if scope_explicit:
        targets = _split_names(names)
        # 用户给了短名时补全为限定名（#print axioms 需全名）
        resolved: list[str] = []
        for n in targets:
            d = find_decl(decls, n) if "." not in n else next(
                (x for x in decls if x.get("full_name") == n), None
            )
            resolved.append(d["full_name"] if d is not None else n)
        targets = resolved
    else:
        targets = [d["full_name"] for d in decls if d["kind"] in TARGET_KINDS]
    if not targets:
        return f"错误：{p.name} 中未找到目标定理（可传 names 指定声明名）。"

    bx = None
    bx_error = ""
    if blueprint and str(blueprint).strip():
        try:
            bx = load_blueprint(_resolve(ctx, blueprint))
        except BlueprintError as exc:
            bx_error = str(exc)

    lean = find_lean_tool("lean")
    lake = find_lean_tool("lake")
    cmd: list[str] | None = None
    if has_lakefile(ctx.cwd) and lake:
        cmd = [lake, "env", "lean", ""]
    elif lean:
        cmd = [lean, ""]
    if cmd is None:
        return "错误：未找到 lean（请安装 elan 工具链并确保 lean 在 PATH 中）。"

    tmp = p.with_name(f"__leanpilot_verify_{p.stem}.lean")
    axioms_map: dict[str, list[str]] = {}
    compile_errors: list[str] = []
    raw_tail = ""
    try:
        tmp_text = text.rstrip("\n") + "\n\n" + "\n".join(f"#print axioms {n}" for n in targets) + "\n"
        tmp.write_text(tmp_text, encoding="utf-8")
        cmd[-1] = str(tmp)
        rc, _elapsed, out = _run(cmd, str(ctx.cwd), timeout)
        if rc is None:
            return f"错误：lean_verify 运行超过 {timeout}s 未结束，已终止。\n{out.strip()[-600:]}"
        axioms_map = parse_axioms_output(out)
        for line in out.splitlines():
            if _ERROR_LINE_RE.search(line):
                compile_errors.append(line.strip())
        if rc != 0 and not compile_errors:
            raw_tail = out.strip()[-500:]
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass

    # 3) 公理门：每个目标结论
    ax_rows: list[tuple[str, str, str]] = []  # (name, verdict ok|sorry|bad|missing, detail)
    target_sorry: list[str] = []
    for name in targets:
        ax = axioms_map.get(name)
        if ax is None:
            for k, v in axioms_map.items():
                if names_match(k, name):
                    ax = v
                    break
        if ax is None:
            ax_rows.append((name, "missing", "未取到（声明未通过编译，或全名与源码不一致）"))
            continue
        if "sorryAx" in ax:
            target_sorry.append(name)
            ax_rows.append((name, "sorry", f"含 sorryAx（依赖公理：{'、'.join(ax)}）"))
            continue
        bad = [a for a in ax if a not in ALLOWED_AXIOMS]
        if bad:
            ax_rows.append((name, "bad", f"违规（非标准公理：{'、'.join(bad)}）"))
        else:
            ax_rows.append((name, "ok", "无公理" if not ax else "、".join(ax)))

    # 4) 陈述比对（蓝图给定时）
    stmt_rows: list[tuple[str, str]] = []
    compared = 0
    mismatch = 0
    if bx is not None:
        nodes = bx.get("nodes", [])
        for name in targets:
            decl = find_decl(decls, name)
            node = next((n for n in nodes if names_match(n.get("lean_name", ""), name)), None)
            if decl is None:
                stmt_rows.append((name, "不一致（源码中找不到该声明）"))
                mismatch += 1
                compared += 1
                continue
            if node is None:
                stmt_rows.append((name, f"未比对（蓝图无 lean_name≈{name} 的节点）"))
                continue
            compared += 1
            expected = normalize_statement(node.get("statement", ""))
            actual = normalize_statement(decl["signature"])
            if expected and expected == actual:
                stmt_rows.append((name, "一致"))
            else:
                mismatch += 1
                stmt_rows.append(
                    (name, f"不一致\n    蓝图：{_clip(expected, 220)}\n    源码：{_clip(actual, 220)}")
                )

    # 汇总判定
    fail_reasons: list[str] = []
    if scope_explicit:
        if target_sorry:
            fail_reasons.append("目标定理含 sorry：" + "、".join(target_sorry))
    elif sorry_lines:
        fail_reasons.append("存在 sorry（第 " + "、".join(str(x) for x in sorry_lines[:10]) + " 行）")
    if not scope_explicit and target_sorry:
        fail_reasons.append("目标定理含 sorry：" + "、".join(target_sorry))
    if axiom_decls:
        fail_reasons.append("自定义 axiom：" + "、".join(f"{n}（第 {ln} 行）" for ln, n in axiom_decls[:6]))
    if compile_errors:
        fail_reasons.append(f"编译错误 {len(compile_errors)} 条")
    bad_ax = [r for r in ax_rows if r[1] in ("missing", "bad")]
    if bad_ax:
        fail_reasons.append("公理不合规：" + "、".join(r[0] for r in bad_ax))
    if bx_error:
        fail_reasons.append(f"蓝图无法读取：{bx_error}")
    if bx is not None and mismatch:
        fail_reasons.append(f"陈述不一致 {mismatch} 处")
    if bx is not None and compared == 0:
        fail_reasons.append("陈述未比对：蓝图里没有与目标 lean_name 对应的节点")
    ok = not fail_reasons

    ok_ax = sum(1 for r in ax_rows if r[1] == "ok")
    head = (
        f"lean_verify {p.name}：{'通过' if ok else '失败'}（目标定理 {len(targets)} 个；"
        f"文件 sorry {len(sorry_lines)} 处；自定义 axiom {len(axiom_decls)} 条；"
        f"公理合规 {ok_ax}/{len(ax_rows)}；"
        + (f"陈述一致 {compared - mismatch}/{compared}" if bx is not None else "未做陈述比对")
        + "）"
    )
    lines = [head]
    lines.append("目标定理：" + "、".join(targets))
    if scope_explicit:
        if target_sorry:
            lines.append("1. sorry（目标定理）：依赖 sorryAx — " + "、".join(target_sorry))
        else:
            lines.append("1. sorry（目标定理）：无")
        if sorry_lines:
            lines.append("   （文件内残留 sorry 行：第 " + "、".join(str(x) for x in sorry_lines[:12]) + " 行，不属本次目标，不计入判定）")
    else:
        lines.append("1. sorry（整文件）：" + ("无" if not sorry_lines else "第 " + "、".join(str(x) for x in sorry_lines) + " 行"))
        if target_sorry:
            lines.append("   （依赖 sorryAx 的目标定理：" + "、".join(target_sorry) + "）")
    lines.append(
        "2. 自定义 axiom："
        + ("无" if not axiom_decls else "；".join(f"第 {ln} 行 {n}" for ln, n in axiom_decls))
    )
    lines.append("3. 公理门（允许公理仅 propext / Classical.choice / Quot.sound）：")
    for name, _verdict, detail in ax_rows:
        lines.append(f"- {name}：{detail}")
    if bx is not None or bx_error:
        lines.append(f"4. 陈述比对（蓝图 {blueprint}）：")
        if bx_error:
            lines.append(f"- {bx_error}")
        for name, res in stmt_rows:
            lines.append(f"- {name}：{res}")
    if compile_errors:
        lines.append(f"5. 编译错误（{len(compile_errors)} 条，前 3 条）：")
        for line in compile_errors[:3]:
            lines.append(f"- {_clip(line, 200)}")
    if raw_tail:
        lines.append("--- 原始输出（尾部）---")
        lines.append(raw_tail)
    if ok:
        lines.append("结论：通过，可回写蓝图 status=proved。")
    else:
        lines.append("结论：不通过——" + "；".join(fail_reasons) + "。不得标记 proved。")
    return "\n".join(lines)


def _verify_project(ctx: ToolContext, blueprint: str, timeout: int = 180) -> str:
    """工程级验收：按蓝图 status=proved 的节点分组到文件，逐文件走完整验证门（含陈述比对）。"""
    bp_arg = str(blueprint or "").strip()
    if not bp_arg:
        return "错误：lean_verify 需要 path（验收单个 .lean 文件）或 blueprint（按蓝图 proved 节点做工程级验收）。"
    try:
        bx = load_blueprint(_resolve(ctx, bp_arg))
    except BlueprintError as exc:
        return f"错误：{exc}"
    nodes = [n for n in bx.get("nodes", []) if n.get("status") == "proved"]
    if not nodes:
        return "错误：蓝图尚无 proved 节点，工程级验收无可验收内容（先逐节点 lean_verify，再 update status=proved）。"

    by_file: dict[str, list[str]] = {}
    skipped: list[str] = []
    for n in nodes:
        if n.get("file") and n.get("lean_name"):
            by_file.setdefault(str(n["file"]), []).append(str(n["lean_name"]))
        else:
            skipped.append(str(n.get("id") or "?"))

    results: list[tuple[str, bool, str]] = []  # (file, ok, 完整输出)
    for file, file_names in by_file.items():
        if not _resolve(ctx, file).exists():
            results.append((file, False, f"错误：文件不存在：{file}"))
            continue
        out = lean_verify(ctx, path=file, names=" ".join(file_names), blueprint=bp_arg, timeout=timeout)
        first = out.splitlines()[0] if out.splitlines() else out
        ok = first.startswith("lean_verify ") and "：通过" in first
        results.append((file, ok, out))

    passed = sum(1 for _f, ok, _d in results if ok)
    ok_all = bool(results) and passed == len(results) and not skipped
    head = (
        f"lean_verify 工程（蓝图 {bp_arg}）：{'通过' if ok_all else '失败'}"
        f"（文件 {len(results)} 个；proved 节点 {len(nodes)} 个；通过文件 {passed}/{len(results)}；"
        f"无法验收节点 {len(skipped)} 个）"
    )
    lines = [head]
    for file, ok, _detail in results:
        lines.append(f"- {file}：{'通过' if ok else '失败'}")
    if skipped:
        lines.append("- 无法验收（缺 file 或 lean_name）：" + "、".join(skipped))
    for file, ok, detail in results:
        if not ok:
            lines.append(f"--- {file} 详细 ---")
            lines.append(detail)
    if ok_all:
        lines.append("结论：工程级验收通过——全部 proved 节点逐文件核验：无 sorry、公理合规、陈述一致。")
    else:
        reasons: list[str] = []
        bad_files = [f for f, ok, _d in results if not ok]
        if bad_files:
            reasons.append("失败文件：" + "、".join(bad_files) + "（详细见上）")
        if skipped:
            reasons.append("无法验收节点：" + "、".join(skipped))
        if not results:
            reasons.append("无可用 file 的 proved 节点")
        lines.append("结论：工程级验收不通过——" + "；".join(reasons) + "。不得对外声称完工。")
    return "\n".join(lines)


VERIFY_TOOLS: list[Tool] = [
    Tool(
        name="lean_verify",
        description=(
            "独立验证门：不看自述，直接验收 Lean 文件——① sorry：未传 names 时整文件不得有 sorry，传 names 时目标定理不得依赖 sorryAx；"
            "② 文件内不得有自定义 axiom 声明；③ 对每个目标定理跑 #print axioms，依赖公理须限于 propext / Classical.choice / Quot.sound；"
            "④ 传 blueprint 时按 lean_name 与蓝图节点逐字比对定理陈述（仅折叠空白）。四项全过才算通过。"
            "省略 path 只传 blueprint 时做工程级验收：按蓝图 proved 节点分组到文件，逐文件走完整验证门并汇总。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "待验收的 .lean 文件；省略且传 blueprint 时做工程级验收"},
                "names": {"type": "string", "description": "目标定理声明名，空格或逗号分隔；省略则整文件验收（全部 theorem / lemma 与全文件 sorry）"},
                "blueprint": {"type": "string", "description": "可选：蓝图文件路径，用于定理陈述逐字比对；省略 path 时必填（工程级验收）"},
                "timeout": {"type": "integer", "description": "超时秒数，默认 180"},
            },
            "required": [],
        },
        handler=lean_verify,
    ),
]
