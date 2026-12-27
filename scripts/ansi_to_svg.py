#!/usr/bin/env python3
"""把真实终端录制（pty 输出，含 ANSI 颜色）渲染成圆角终端窗口风格的 SVG。

用法：
    python3 scripts/ansi_to_svg.py IN.txt OUT.svg --title "leanpilot — demo" \
        --ranges "3-29,94-97" [--list]

说明：
- 只做展示层处理：还原 ANSI 颜色、去掉孤立的转义残片、折叠思考动画帧、
  把只含空白的行清理掉；不编造任何文本。
- SVG 文本可直接提交到 Git 仓库并在 GitHub README 中显示。
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path
from xml.sax.saxutils import escape

SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
SPINNER_RE = re.compile(rf"^\s*[{SPIN}]\s+思考中")
ANSI_RE = re.compile(r"\x1b\[([0-9;?]*)([A-Za-z])")
STRAY_SGR_RE = re.compile(r"(?<!\x1b)\[(\d+(?:;\d+)*)m")

DEFAULT_FG = "#d7deea"
BG_TOP = "#0e1524"
BG_BOT = "#080c15"

TITLE_BAR = 38.0
PAD_X = 24.0
PAD_TOP = 16.0
PAD_BOTTOM = 22.0
FONT_SIZE = 15.0
CELL = 9.0
LINE_H = 23.0


def xterm256(n: int) -> str:
    base = [
        "#000000", "#cd0000", "#00cd00", "#cdcd00", "#0000ee", "#cd00cd", "#00cdcd", "#e5e5e5",
        "#7f7f7f", "#ff0000", "#00ff00", "#ffff00", "#5c5cff", "#ff00ff", "#00ffff", "#ffffff",
    ]
    if n < 16:
        return base[n]
    if n < 232:
        n -= 16
        r, g, b = n // 36, (n % 36) // 6, n % 6
        conv = [0, 95, 135, 175, 215, 255]
        return f"#{conv[r]:02x}{conv[g]:02x}{conv[b]:02x}"
    v = 8 + (n - 232) * 10
    return f"#{v:02x}{v:02x}{v:02x}"


def normalize(raw: str) -> list[str]:
    raw = raw.replace("\r\n", "\n")
    # pty 在行内用 \r 覆盖旧帧（如思考动画），保留最后一次覆盖后的内容
    lines = []
    for line in raw.split("\n"):
        if "\r" in line:
            line = line.split("\r")[-1]
        # 去掉退格等控制字符（保留 ESC 供 ANSI 解析），否则生成的 SVG 不是合法 XML
        line = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1a\x1c-\x1f\x7f]", "", line)
        lines.append(line.rstrip())
    text = "\n".join(lines)
    # input()/readline 在 pty 下有时会吞掉提示符前的 ESC，把残留的 [38;...m 还原
    text = STRAY_SGR_RE.sub(lambda m: "\x1b[" + m.group(1) + "m", text)
    # 去掉 harness 的尾注；清理提示符行的折行填充空格
    out = []
    for line in text.split("\n"):
        if line.startswith("The workspace directory is "):
            break
        if ANSI_RE.sub("", line).lstrip().startswith("›"):
            line = re.sub(r" {2,}", " ", line)
        out.append(line)
    # 折叠思考动画：同一段连续帧只保留最后（带耗时）一帧
    collapsed: list[str] = []
    i = 0
    while i < len(out):
        if SPINNER_RE.match(out[i]):
            j = i
            while j + 1 < len(out) and (SPINNER_RE.match(out[j + 1]) or not out[j + 1].strip()):
                if SPINNER_RE.match(out[j + 1]):
                    j += 1
                else:
                    # 空白行后面若还是动画帧则继续，否则结束本段
                    k = j + 1
                    while k < len(out) and not out[k].strip():
                        k += 1
                    if k < len(out) and SPINNER_RE.match(out[k]):
                        j = k
                    else:
                        break
            collapsed.append(out[j])
            i = j + 1
            continue
        collapsed.append(out[i])
        i += 1
    # 去掉动画残留的纯空白行与首尾多余空行
    cleaned = [ln for ln in collapsed if ln.strip() != "" or ln == ""]
    while cleaned and not cleaned[0].strip():
        cleaned.pop(0)
    while cleaned and not cleaned[-1].strip():
        cleaned.pop()
    return cleaned


def char_width(ch: str) -> int:
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def parse_ansi(line: str):
    """返回 [(char, style), ...]；style = (fg, bold, dim)。"""
    state = {"fg": None, "bold": False, "dim": False}
    cells = []
    pos = 0
    for m in ANSI_RE.finditer(line):
        for ch in line[pos:m.start()]:
            cells.append((ch, (state["fg"], state["bold"], state["dim"])))
        pos = m.end()
        if m.group(2) != "m":
            continue
        params = [p for p in m.group(1).split(";") if p != ""] or ["0"]
        i = 0
        while i < len(params):
            p = int(params[i])
            if p == 0:
                state.update(fg=None, bold=False, dim=False)
            elif p == 1:
                state["bold"] = True
            elif p == 2:
                state["dim"] = True
            elif p == 22:
                state["bold"] = False
                state["dim"] = False
            elif p == 39:
                state["fg"] = None
            elif p == 38 and i + 1 < len(params):
                mode = params[i + 1]
                if mode == "5" and i + 2 < len(params):
                    state["fg"] = xterm256(int(params[i + 2]))
                    i += 2
                elif mode == "2" and i + 4 < len(params):
                    r, g, b = (int(params[i + 2 + k]) for k in range(3))
                    state["fg"] = f"#{r:02x}{g:02x}{b:02x}"
                    i += 4
            elif 30 <= p <= 37 or 90 <= p <= 97:
                state["fg"] = xterm256(p - 30 if p < 90 else p - 90 + 8)
            i += 1
    for ch in line[pos:]:
        cells.append((ch, (state["fg"], state["bold"], state["dim"])))
    return cells


def wrap_cells(cells, max_cols: int):
    """按显示宽度折行（CJK 占 2 列），不丢字符。"""
    if max_cols <= 0:
        return [cells]
    rows = []
    cur = []
    width = 0
    for ch, style in cells:
        w = char_width(ch)
        if width + w > max_cols and cur:
            rows.append(cur)
            cur = []
            width = 0
        cur.append((ch, style))
        width += w
    rows.append(cur)
    return rows


def build_svg(lines: list[tuple[str, bool]], title: str, wrap: int = 0) -> str:
    """lines: [(text, is_gap)]，is_gap 表示省略号分隔行。"""
    rows = []
    max_cols = 0
    for text, is_gap in lines:
        if is_gap:
            rows.append(([("⋮", (None, False, True))], 1))
            max_cols = max(max_cols, 1)
        else:
            cells = parse_ansi(text.replace("\t", "    "))
            for chunk in wrap_cells(cells, wrap):
                rows.append((chunk, sum(char_width(c) for c, _ in chunk)))
                max_cols = max(max_cols, rows[-1][1])
    max_cols = max(max_cols, 20)
    width = PAD_X * 2 + max_cols * CELL
    height = TITLE_BAR + PAD_TOP + len(rows) * LINE_H + PAD_BOTTOM

    out = []
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.0f} {height:.0f}" role="img" aria-label="{escape(title)}">'
    )
    out.append("<defs>")
    out.append(
        f'<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{BG_TOP}"/><stop offset="1" stop-color="{BG_BOT}"/></linearGradient>'
    )
    out.append(
        '<linearGradient id="bar" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#182236"/><stop offset="1" stop-color="#111927"/></linearGradient>'
    )
    out.append(
        '<filter id="shadow" x="-10%" y="-10%" width="120%" height="130%">'
        '<feDropShadow dx="0" dy="8" stdDeviation="10" flood-color="#000" flood-opacity="0.45"/></filter>'
    )
    out.append(
        '<linearGradient id="sheen" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#ffffff" stop-opacity="0.06"/>'
        '<stop offset="0.35" stop-color="#ffffff" stop-opacity="0"/></linearGradient>'
    )
    out.append("</defs>")

    out.append(
        f'<rect x="4" y="4" width="{width - 8:.0f}" height="{height - 8:.0f}" rx="14" ry="14" '
        f'fill="url(#bg)" stroke="#2a3648" stroke-width="1.2" filter="url(#shadow)"/>'
    )
    # 标题栏
    out.append(
        f'<path d="M18 4 H{width - 18:.0f} Q{width - 4:.0f} 4 {width - 4:.0f} 18 V{TITLE_BAR:.0f} '
        f'H4 V18 Q4 4 18 4 Z" fill="url(#bar)"/>'
    )
    out.append(
        f'<line x1="4" y1="{TITLE_BAR:.0f}" x2="{width - 4:.0f}" y2="{TITLE_BAR:.0f}" '
        f'stroke="#26324a" stroke-width="1"/>'
    )
    cy = TITLE_BAR / 2
    for idx, color in enumerate(("#ff5f57", "#febc2e", "#28c840")):
        out.append(f'<circle cx="{22 + idx * 20}" cy="{cy:.1f}" r="6" fill="{color}"/>')
    out.append(
        f'<text x="{width / 2:.1f}" y="{cy + 4.5:.1f}" text-anchor="middle" '
        f'font-family="\'JetBrains Mono\',\'SF Mono\',\'Cascadia Mono\',Menlo,Consolas,monospace" '
        f'font-size="12.5" fill="#8d9bb2">{escape(title)}</text>'
    )
    out.append(
        f'<rect x="4" y="4" width="{width - 8:.0f}" height="{height - 8:.0f}" rx="14" ry="14" '
        f'fill="url(#sheen)" pointer-events="none"/>'
    )

    font = (
        "'JetBrains Mono','SF Mono','Cascadia Mono','Fira Code','DejaVu Sans Mono',"
        "'Noto Sans Mono CJK SC','Sarasa Mono SC',Consolas,monospace"
    )
    base_y = TITLE_BAR + PAD_TOP + FONT_SIZE * 0.82

    # 收集全部样式，用 <style> 里的 class 复用，压缩 SVG 体积
    style_classes: dict[tuple, str] = {}
    css_rules: list[str] = []

    def class_for(style) -> str:
        if style not in style_classes:
            name = f"s{len(style_classes)}"
            style_classes[style] = name
            fg, bold, dim = style
            rules = []
            if fg:
                rules.append(f"fill:{fg}")
            if bold:
                rules.append("font-weight:700")
            if dim:
                rules.append("opacity:.55")
            css_rules.append(f".{name}{{{';'.join(rules)}}}" if rules else f".{name}{{}}")
        return style_classes[style]

    body: list[str] = []
    for row_idx, (cells, _cols) in enumerate(rows):
        y = base_y + row_idx * LINE_H
        if len(cells) == 1 and cells[0][0] == "⋮":
            body.append(f'<text x="{PAD_X:.0f}" y="{y:.1f}" fill="#5b6b84" opacity="0.8">⋮</text>')
            continue
        body.append(f'<text x="{PAD_X:.0f}" y="{y:.1f}" xml:space="preserve">')
        run_style = None
        run_text: list[str] = []
        for ch, style in cells:
            if style != run_style and run_text:
                cls = class_for(run_style)
                body.append(f'<tspan class="{cls}">{escape("".join(run_text))}</tspan>')
                run_text = []
            run_style = style
            run_text.append(ch)
        if run_text:
            cls = class_for(run_style)
            body.append(f'<tspan class="{cls}">{escape("".join(run_text))}</tspan>')
        body.append("</text>")
    out.insert(1, "<style>" + "".join(css_rules) + "</style>")
    out.append(
        f'<g font-family="{font}" font-size="{FONT_SIZE}" fill="{DEFAULT_FG}">'
    )
    out.extend(body)
    out.append("</g>")

    out.append("</svg>")
    return "\n".join(out) + "\n"


def parse_ranges(spec: str | None, total: int) -> list[tuple[int, int]]:
    if not spec:
        return [(1, total)]
    ranges = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            ranges.append((max(1, int(a)), min(total, int(b))))
        else:
            n = int(part)
            ranges.append((n, n))
    return ranges


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("output", nargs="?")
    ap.add_argument("--title", default="leanpilot")
    ap.add_argument("--ranges", default=None, help='1-based line ranges after preprocessing, e.g. "1-20,35-60"')
    ap.add_argument("--wrap", type=int, default=0, help="按显示列宽折行（0 为不折行）")
    ap.add_argument("--list", action="store_true", help="打印预处理后的带行号内容后退出")
    args = ap.parse_args(argv)

    raw = Path(args.input).read_text(encoding="utf-8", errors="replace")
    lines = normalize(raw)
    if args.list:
        for i, ln in enumerate(lines, 1):
            plain = ANSI_RE.sub("", ln)
            print(f"{i:03d}|{plain}")
        return 0
    if not args.output:
        ap.error("需要输出 SVG 路径（或使用 --list）")
    selected: list[tuple[str, bool]] = []
    ranges = parse_ranges(args.ranges, len(lines))
    prev_end = 0
    for idx, (a, b) in enumerate(ranges):
        if idx > 0 and a > prev_end + 1:
            selected.append(("", True))
        for n in range(a, b + 1):
            selected.append((lines[n - 1], False))
        prev_end = b
    svg = build_svg(selected, args.title, wrap=args.wrap)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")
    print(f"wrote {out_path} ({len(selected)} rows, {len(svg)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
