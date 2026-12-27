"""终端输出与交互：配色、图标、工具摘要、思考动画、确认询问。

只在标准输出是终端且未设置 NO_COLOR 时启用颜色与动画；管道 / 重定向 / 测试下输出纯文本。
"""

from __future__ import annotations

import os
import shutil
import sys
import threading
import time

ICON_DOT = "●"
ICON_OK = "✓"
ICON_BAD = "✗"
ICON_BAR = "⎿"
SPIN_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def _is_tty(stream) -> bool:
    try:
        return bool(stream.isatty())
    except Exception:
        return False


# 颜色开关在导入时判定；测试可改 ui._COLOR / ui._UNICODE 强制纯文本
_COLOR = _is_tty(sys.stdout) and not os.environ.get("NO_COLOR") and os.environ.get("TERM", "") != "dumb"
_TRUE = os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit")
_UNICODE = "utf" in (getattr(sys.stdout, "encoding", "") or "").lower()

# 调色板：真彩终端用柔和真彩，其余用 256 色；dim 用 SGR 2 最通用
_PALETTE = (
    {
        "accent": "38;2;130;190;255",
        "ok": "38;2;126;217;143",
        "err": "38;2;240;120;124",
        "warn": "38;2;250;204;92",
        "violet": "38;2;186;160;255",
    }
    if _TRUE
    else {
        "accent": "38;5;117",
        "ok": "38;5;114",
        "err": "38;5;203",
        "warn": "38;5;179",
        "violet": "38;5;141",
    }
)


def _s(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def dim(t: str) -> str:
    return _s(t, "2")


def bold(t: str) -> str:
    return _s(t, "1")


def cyan(t: str) -> str:
    return _s(t, _PALETTE["accent"])


def green(t: str) -> str:
    return _s(t, _PALETTE["ok"])


def red(t: str) -> str:
    return _s(t, _PALETTE["err"])


def yellow(t: str) -> str:
    return _s(t, _PALETTE["warn"])


def violet(t: str) -> str:
    return _s(t, _PALETTE["violet"])


def _icon(uni: str, ascii_fallback: str) -> str:
    return uni if _UNICODE else ascii_fallback


def divider() -> str:
    cols = min(shutil.get_terminal_size((80, 24)).columns, 96)
    return dim("─" * max(20, cols - 2))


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
        target = args.get("path") or args.get("blueprint") or ""
        return _short(f"{target}{extra}", 100)
    return _short(args, 80)


def banner(
    version: str,
    model: str,
    cwd: str,
    provider: str = "",
    base_url: str = "",
    key_masked: str = "",
    tools: int = 0,
) -> None:
    """启动横幅：圆角框 + 关键信息一行一项。"""
    if _UNICODE:
        tl, v, bl = "╭─", "│", "╰─"
    else:
        tl, v, bl = "+-", "|", "+-"
    title = (
        f"{cyan(_icon(ICON_DOT, '*'))} {bold('LeanPilot')} {dim('v' + version)}  {dim('·')}  "
        f"{violet('自研终端 AI 编程智能体')}  {dim('·')}  {dim('Lean 4 形式化证明')}"
    )
    print(f"  {dim(tl)} {title}")
    print(f"  {dim(v)}  {dim('模型')} {bold(model)}" + (f"  {dim('·')}  {dim('接口')} {provider}" if provider else ""))
    parts = []
    if key_masked:
        parts.append(f"{dim('密钥')} {key_masked}")
    if base_url:
        parts.append(f"{dim('地址')} {_short(base_url, 48)}")
    if parts:
        print(f"  {dim(v)}  " + f"  {dim('·')}  ".join(parts))
    print(f"  {dim(v)}  {dim('目录')} {_short(cwd, 64)}")
    ready = f"{tools} 个工具就绪  {dim('·')}  " if tools else ""
    print(f"  {dim(bl)} {dim(ready + '/help 帮助 · /status 状态 · /clear 清空 · Ctrl-D 退出')}")
    print()


def print_tool_call(name: str, args: dict) -> None:
    print(f"{cyan(_icon(ICON_DOT, '*'))} {bold(name)}  {dim(summarize_tool(name, args))}")


def _verdict(result: str) -> str:
    """按结果首行粗判：bad / good / neutral。"""
    first = result.splitlines()[0] if result.splitlines() else ""
    if result.startswith("错误") or "：失败" in first or "不通过" in first:
        return "bad"
    if result.startswith("exit_code:") and not result.startswith("exit_code: 0"):
        return "bad"
    if "：通过" in first or "成功" in first or first.startswith("已") or result.startswith("exit_code: 0"):
        return "good"
    return "neutral"


def print_tool_result(result: str) -> None:
    """工具结果：首行带 ✓ / ✗ / ⎿ 图标，错误标红，其余淡色。"""
    text = result if len(result) <= 900 else result[:550] + " … " + result[-300:]
    lines = text.splitlines() or [""]
    verdict = _verdict(result)
    if verdict == "bad":
        mark, paint = red(_icon(ICON_BAD, "x")), red
    elif verdict == "good":
        mark, paint = green(_icon(ICON_OK, "+")), dim
    else:
        mark, paint = dim(_icon(ICON_BAR, "`-")), dim
    for i, line in enumerate(lines[:14]):
        prefix = f"  {mark} " if i == 0 else "    "
        print(paint(prefix + _short(line, 200)))
    if len(lines) > 14:
        print(dim(f"    …（共 {len(lines)} 行）"))


class Spinner:
    """模型思考期间的终端进度动画（后台线程写 stderr；非终端自动静默）。"""

    def __init__(self, text: str = "思考中", stream=None, enabled: bool | None = None, interval: float = 0.09):
        self.text = text
        self.stream = stream if stream is not None else sys.stderr
        if enabled is None:
            enabled = _is_tty(self.stream) and not os.environ.get("NO_COLOR") and os.environ.get("TERM", "") != "dumb"
        self.enabled = enabled
        self.interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._t0 = 0.0
        self._width = 0

    def start(self) -> "Spinner":
        if not self.enabled or (self._thread is not None and self._thread.is_alive()):
            return self
        self._stop.clear()
        self._t0 = time.monotonic()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def _run(self) -> None:
        frames = SPIN_FRAMES if _UNICODE else "|/-\\"
        i = 0
        while not self._stop.is_set():
            elapsed = time.monotonic() - self._t0
            line = f"  {frames[i % len(frames)]} {self.text}… {elapsed:4.1f}s"
            pad = max(0, self._width - len(line))
            try:
                self.stream.write("\r" + line + " " * pad)
                self.stream.flush()
            except Exception:
                return
            self._width = len(line)
            i += 1
            self._stop.wait(self.interval)

    def stop(self) -> None:
        if not self.enabled:
            return
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None
        try:
            if self._width:
                self.stream.write("\r" + " " * self._width + "\r")
                self.stream.flush()
        except Exception:
            pass
        self._width = 0


def ask_confirm(name: str, summary: str) -> str:
    """询问是否放行变更类工具：回车或 y 允许 / n 拒绝 / a 全部允许。"""
    prompt = (
        f"{yellow('?')} 允许 {bold(name)} {dim(summary)} ？"
        f"{dim('[回车/y] 允许 · [n] 拒绝 · [a] 全部允许：')}"
    )
    try:
        ans = input(prompt).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return "n"
    if ans in ("", "y", "yes", "是"):
        return "y"
    if ans in ("a", "all", "全部"):
        return "a"
    return "n"
