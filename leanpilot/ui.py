"""终端输出与交互：颜色、工具摘要、确认询问。"""

from __future__ import annotations

import os
import sys

_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _s(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def dim(t: str) -> str:
    return _s(t, "2")


def bold(t: str) -> str:
    return _s(t, "1")


def cyan(t: str) -> str:
    return _s(t, "36")


def green(t: str) -> str:
    return _s(t, "32")


def red(t: str) -> str:
    return _s(t, "31")


def yellow(t: str) -> str:
    return _s(t, "33")


def _short(value: object, limit: int = 80) -> str:
    v = " ".join(str(value).split())
    return v if len(v) <= limit else v[: limit - 1] + "…"


def summarize_tool(name: str, args: dict) -> str:
    """把工具调用压成一行摘要，供界面显示和确认询问使用。"""
    if name == "read":
        return str(args.get("path", ""))
    if name == "write":
        return f"{args.get('path', '')}（{len(str(args.get('content', '')))} 字符）"
    if name == "edit":
        return str(args.get("path", ""))
    if name == "bash":
        return _short(args.get("command", ""), 100)
    if name == "web_search":
        return _short(args.get("query", ""), 80)
    if name == "web_fetch":
        return _short(args.get("url", ""), 100)
    if name == "lean_build":
        return _short(args.get("targets", "") or "（默认目标）", 80)
    if name == "lean_check":
        return str(args.get("path", ""))
    if name == "lean_diagnostics":
        return str(args.get("path", ""))
    if name == "lean_goal":
        return f"{args.get('path', '')}:{args.get('line', '?')}:{args.get('column', 1)}"
    if name == "lean_step":
        return _short(f"{args.get('path', '')}:{args.get('line', '?')} ⟶ {args.get('tactic', '')}", 100)
    if name == "lean_search":
        return _short(f"{args.get('query', '')}（{args.get('source', 'auto')}）", 80)
    if name == "paper_search":
        return _short(f"{args.get('query', '')}（{args.get('source', 'auto')}）", 80)
    if name == "paper_theorems":
        extra = " +Mathlib" if args.get("match_mathlib") else ""
        return _short(f"{args.get('target', '')}{extra}", 80)
    if name == "blueprint":
        action = args.get("action", "?")
        tail = args.get("id") or args.get("path") or ""
        return _short(f"{action} {tail}", 80)
    if name == "lean_verify":
        extra = f" [{args.get('names')}]" if args.get("names") else ""
        return _short(f"{args.get('path', '')}{extra}", 100)
    return _short(args, 80)


def banner(version: str, model: str, cwd: str) -> None:
    print(f"{cyan('LeanPilot')} v{version} {dim('· 自研终端 AI 编程智能体（Lean 4 形式化证明）')}")
    print(dim(f"模型 {model} · 工作目录 {cwd}"))
    print(dim("输入任务回车执行；/clear 清空上下文，/help 查看帮助，Ctrl-D 退出。"))
    print()


def print_tool_call(name: str, args: dict) -> None:
    print(f"{cyan('●')} {bold(name)} {dim(summarize_tool(name, args))}")


def print_tool_result(result: str) -> None:
    text = result if len(result) <= 900 else result[:550] + " … " + result[-300:]
    lines = text.splitlines() or [""]
    bad = (
        result.startswith("错误")
        or "：失败" in result.splitlines()[0]
        or (result.startswith("exit_code:") and not result.startswith("exit_code: 0"))
    )
    paint = red if bad else dim
    for i, line in enumerate(lines[:16]):
        prefix = "  ⎿ " if i == 0 else "    "
        print(paint(prefix + _short(line, 200)))
    if len(lines) > 16:
        print(paint(f"    …（共 {len(lines)} 行）"))


def ask_confirm(name: str, summary: str) -> str:
    """询问是否放行变更类工具，返回 'y' / 'n' / 'a'（全部允许）。"""
    prompt = f"{yellow('?')} 允许执行 {bold(name)} {dim(summary)} ？[y]允许 / [n]拒绝 / [a]全部允许："
    try:
        ans = input(prompt).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return "n"
    if ans in ("y", "yes", "是"):
        return "y"
    if ans in ("a", "all", "全部"):
        return "a"
    return "n"
