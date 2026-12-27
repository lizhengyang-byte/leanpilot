"""Lean 4 专用工具：lean_build / lean_check / lean_diagnostics / lean_goal / lean_step。

- lean_build、lean_check：调用 lake / lean 命令，解析文本诊断
- lean_diagnostics、lean_goal：走 Lean 自带 LSP（lean --server）
- lean_step：临时插入 / 替换一行 tactic 试跑，取执行后的剩余目标与新增诊断（不写回原文件）
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import time

from ..lean_lsp import (
    SEVERITY_NAMES,
    LeanLSPError,
    LeanUnavailable,
    find_lean_tool,
    get_session,
    has_lakefile,
)
from . import Tool, ToolContext
from .bash import _decode
from .fs import _resolve

MAX_DIAGS = 25
MAX_MSG_CHARS = 400

_DIAG_RE = re.compile(
    r"^(?:(?P<sev1>error|warning|information|info):\s+)?"
    r"(?P<file>.+?):(?P<line>\d+):(?P<col>\d+):\s*"
    r"(?:(?P<sev2>error|warning|information|info):\s*)?"
    r"(?P<msg>.*)$"
)

# lake / lean 的进度与收尾提示行，不属于诊断
_NOISE_PREFIXES = (
    "trace:", "info: [", "✔", "✖", "⚠", "ℹ", "Some required targets", "error: build failed",
    "Build completed", "Build failed", "info: build",
)


def parse_diagnostics(output: str) -> list[dict]:
    """从 `lake build` / `lake env lean` 的文本输出中解析诊断。

    兼容两种格式：
      Lake：`error: Leanproj/Basic.lean:4:2: omega could not prove the goal:`
      Lean：`Basic.lean:4:2: error: omega could not prove the goal:`
    多行消息（反例、Hint、Note）合并进同一条诊断。
    """
    diags: list[dict] = []
    current: dict | None = None
    for raw in output.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(_NOISE_PREFIXES):
            current = None
            continue
        m = _DIAG_RE.match(line)
        if m:
            sev = (m.group("sev1") or m.group("sev2") or "info").replace("information", "info")
            current = {
                "severity": sev,
                "file": m.group("file").strip(),
                "line": int(m.group("line")),
                "col": int(m.group("col")),
                "message": m.group("msg").strip(),
            }
            diags.append(current)
        elif current is not None and len(current["message"]) < 600:
            current["message"] = (current["message"] + " " + stripped).strip()
    return diags


def _one_line(text: str, limit: int = MAX_MSG_CHARS) -> str:
    s = " ".join(str(text).split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _format_cli_result(kind: str, rc: int | None, elapsed: float, diags: list[dict], raw: str) -> str:
    errors = [d for d in diags if d["severity"] == "error"]
    warnings = [d for d in diags if d["severity"] == "warning"]
    head = (
        f"{kind}：{'成功' if rc == 0 else '失败'}"
        f"（exit {rc}，耗时 {elapsed:.1f}s，错误 {len(errors)}，警告 {len(warnings)}）"
    )
    lines = [head]
    shown = (errors + warnings)[:MAX_DIAGS]
    for d in shown:
        lines.append(f"- {d['file']}:{d['line']}:{d['col']} [{d['severity']}] {_one_line(d['message'])}")
    hidden = len(errors) + len(warnings) - len(shown)
    if hidden > 0:
        lines.append(f"- …（另有 {hidden} 条诊断未列出）")
    if rc != 0 and not errors:
        tail = raw.strip()[-1200:]
        if tail:
            lines.append("--- 原始输出（尾部）---")
            lines.append(tail)
    return "\n".join(lines)


def _run(cmd: list[str], cwd: str, timeout: int) -> tuple[int | None, float, str]:
    """运行子进程并合并输出；超时时连同子进程组一并终止（避免遗留 lean 进程）。"""
    start = time.monotonic()
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=(os.name == "posix"),
    )
    try:
        out, _ = proc.communicate(timeout=timeout)
        return proc.returncode, time.monotonic() - start, _decode(out or b"")
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
        else:
            proc.kill()
        try:
            out, _ = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            out = b""
        return None, time.monotonic() - start, _decode(out or b"")


# ---------------------------------------------------------------- 工具实现


def lean_build(ctx: ToolContext, targets: str = "", timeout: int = 600) -> str:
    lake = find_lean_tool("lake")
    if not lake:
        return "错误：未找到 lake（请安装 elan 工具链并确保 lake 在 PATH 中）。"
    if not has_lakefile(ctx.cwd):
        return "错误：当前目录没有 lakefile（lakefile.lean / lakefile.toml），无法 lake build；可改用 lean_check 检查单文件。"
    try:
        timeout = max(10, min(int(timeout or 600), 1800))
    except (TypeError, ValueError):
        timeout = 600
    extra = str(targets or "").split()
    cmd = [lake, "build", *extra]
    rc, elapsed, out = _run(cmd, str(ctx.cwd), timeout)
    if rc is None:
        return f"错误：lake build 超过 {timeout}s 未结束，已终止。\n{out.strip()[-800:]}"
    diags = parse_diagnostics(out)
    kind = "lake build" + (f" {' '.join(extra)}" if extra else "")
    summary = _format_cli_result(kind, rc, elapsed, diags, out)
    if rc == 0 and not extra and "no targets specified and no default targets configured" in out:
        summary += (
            "\n注意：工程未配置 defaultTargets，本次 lake build 实际没有构建任何目标（Nothing to build），"
            "不能据此认为 Lean 文件已验证；请传 targets（如模块名）或在 lakefile 中设置 defaultTargets。"
        )
    return summary


def lean_check(ctx: ToolContext, path: str, timeout: int = 120) -> str:
    p = _resolve(ctx, path)
    if not p.exists():
        return f"错误：文件不存在：{p}"
    try:
        timeout = max(10, min(int(timeout or 120), 1200))
    except (TypeError, ValueError):
        timeout = 120
    cmd: list[str] | None = None
    if has_lakefile(ctx.cwd):
        lake = find_lean_tool("lake")
        if lake:
            cmd = [lake, "env", "lean", str(p)]
    if cmd is None:
        lean = find_lean_tool("lean")
        if not lean:
            return "错误：未找到 lean（请安装 elan 工具链并确保 lean 在 PATH 中）。"
        cmd = [lean, str(p)]
    rc, elapsed, out = _run(cmd, str(ctx.cwd), timeout)
    if rc is None:
        return f"错误：lean 检查超过 {timeout}s 未结束，已终止。\n{out.strip()[-800:]}"
    diags = parse_diagnostics(out)
    return _format_cli_result(f"lean check {p.name}", rc, elapsed, diags, out)


def lean_diagnostics(ctx: ToolContext, path: str, timeout: int = 120) -> str:
    p = _resolve(ctx, path)
    if not p.exists():
        return f"错误：文件不存在：{p}"
    try:
        diags = get_session(ctx.cwd).diagnostics(p, timeout=float(timeout or 120))
    except (LeanUnavailable, LeanLSPError) as exc:
        return f"错误：{exc}"
    errs = [d for d in diags if d.get("severity") == 1]
    warns = [d for d in diags if d.get("severity") == 2]
    lines = [f"{p.name} 诊断：错误 {len(errs)}，警告 {len(warns)}" + ("（通过）" if not diags else "")]
    ordered = sorted(diags, key=lambda d: (d["range"]["start"]["line"], d["range"]["start"]["character"]))
    for d in ordered[:30]:
        start = d["range"]["start"]
        sev = SEVERITY_NAMES.get(d.get("severity"), "info")
        lines.append(f"- {start['line'] + 1}:{start['character'] + 1} [{sev}] {_one_line(d.get('message', ''))}")
    if len(ordered) > 30:
        lines.append(f"- …（另有 {len(ordered) - 30} 条未列出）")
    return "\n".join(lines)


def _clean_rendered(rendered: str) -> str:
    lines = rendered.strip().splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def lean_goal(ctx: ToolContext, path: str, line: int, column: int = 1, timeout: int = 120) -> str:
    p = _resolve(ctx, path)
    if not p.exists():
        return f"错误：文件不存在：{p}"
    try:
        ln = int(line)
        col = int(column or 1)
    except (TypeError, ValueError):
        return "错误：line / column 必须是整数（行、列均从 1 开始）。"
    if ln < 1 or col < 1:
        return "错误：line / column 必须 ≥ 1（从 1 开始计数）。"
    try:
        result = get_session(ctx.cwd).goal(p, ln, col, timeout=float(timeout or 120))
    except (LeanUnavailable, LeanLSPError) as exc:
        return f"错误：{exc}"
    goals = (result or {}).get("goals") or []
    rendered = _clean_rendered((result or {}).get("rendered") or "")
    if not goals or rendered in ("", "no goals"):
        return f"{p.name}:{ln}:{col} 该位置没有证明目标（no goals）。"
    return f"{p.name}:{ln}:{col} 证明目标（{len(goals)} 个）：\n{rendered}"


def lean_step(
    ctx: ToolContext, path: str, line: int, tactic: str, mode: str = "insert", timeout: int = 120
) -> str:
    p = _resolve(ctx, path)
    if not p.exists():
        return f"错误：文件不存在：{p}"
    tac = str(tactic).strip()
    if not tac or "\n" in tac:
        return "错误：tactic 必须是单行非空文本。"
    how = str(mode or "insert").strip().lower()
    if how not in ("insert", "replace"):
        return "错误：mode 只能是 insert（插入到该行之后）或 replace（替换该行）。"
    source = p.read_text(encoding="utf-8", errors="replace")
    lines = source.splitlines()
    try:
        idx = int(line)
    except (TypeError, ValueError):
        return "错误：line 必须是整数（从 1 开始）。"
    if idx < 1 or idx > len(lines):
        return f"错误：line={line} 超出文件行数（1–{len(lines)}）。为防止插错位置，本工具不自动纠正。"

    target = lines[idx - 1]
    if how == "replace":
        indent = len(target) - len(target.lstrip(" "))
        pad = " " * indent
        inserted = f"{pad}{tac}"
        new_lines = lines[: idx - 1] + [inserted] + lines[idx:]
        probe_line = idx
        probe_col = indent + len(tac) + 1
        header = f"已在第 {probe_line} 行用 tactic 替换并试跑：{tac}（缩进 {indent}，不写回原文件）"
    else:
        indent = len(target) - len(target.lstrip(" "))
        if target.rstrip().endswith("by"):
            indent += 2
        pad = " " * indent
        inserted = f"{pad}{tac}"
        new_lines = lines[:idx] + [inserted] + lines[idx:]
        probe_line = idx + 1  # 1 起始：插入行
        probe_col = indent + len(tac) + 1
        header = f"已在第 {probe_line} 行试跑 tactic：{tac}（缩进 {indent}，不写回原文件）"

    tmp = p.parent / f".leanpilot_step_{p.stem}.lean"
    tmp.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    try:
        session = get_session(ctx.cwd)
        diags = session.diagnostics(tmp, timeout=float(timeout or 120))
        goal = session.goal(tmp, probe_line, probe_col, timeout=float(timeout or 120))
    except (LeanUnavailable, LeanLSPError) as exc:
        return f"错误：{exc}"
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass

    out = [header]
    goals = (goal or {}).get("goals") or []
    rendered = _clean_rendered((goal or {}).get("rendered") or "")
    if not goals or rendered in ("", "no goals"):
        out.append("执行后：无剩余目标（no goals）。")
    else:
        out.append(f"执行后剩余目标（{len(goals)} 个）：\n{rendered}")

    after = [
        d
        for d in sorted(diags, key=lambda d: (d["range"]["start"]["line"], d["range"]["start"]["character"]))
        if d["range"]["start"]["line"] + 1 >= probe_line and d.get("severity") in (1, 2)
    ]
    if after:
        out.append(f"插入行及之后的诊断（{len(after)} 条）：")
        for d in after[:10]:
            start = d["range"]["start"]
            sev = SEVERITY_NAMES.get(d.get("severity"), "info")
            out.append(f"- {start['line'] + 1}:{start['character'] + 1} [{sev}] {_one_line(d.get('message', ''))}")
        if len(after) > 10:
            out.append(f"- …（另有 {len(after) - 10} 条未列出）")
    else:
        out.append("插入行及之后：无错误、无警告。")
    if how == "insert" and any(
        d["range"]["start"]["line"] + 1 == probe_line
        and d.get("severity") == 1
        and "no goals to be solved" in (d.get("message") or "").lower()
        for d in diags
    ):
        out.append(
            "提示：插入行执行前目标已闭合（锚点行本身已结束目标，如 sorry / skip），请改用 mode=replace 替换目标行，或改在更早的目标行之后插入。"
        )
    return "\n".join(out)


LEAN_TOOLS: list[Tool] = [
    Tool(
        name="lean_build",
        description=(
            "在 Lake 工程中运行 `lake build [targets]`，返回成功/失败、错误与警告清单（只读摘要，不回灌全部原始输出）。"
            "改完 Lean 文件后的首选验证手段。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "targets": {"type": "string", "description": "可选，构建目标（如模块名 Leanproj.Basic），多个用空格分隔；省略为默认目标"},
                "timeout": {"type": "integer", "description": "超时秒数，默认 600，上限 1800"},
            },
        },
        handler=lean_build,
    ),
    Tool(
        name="lean_check",
        description=(
            "用 `lake env lean <file>`（无工程时用 `lean <file>`）检查单个 Lean 文件，返回错误与警告清单。"
            "比 lake build 快，适合只改了一个文件时快速核对。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Lean 文件路径"},
                "timeout": {"type": "integer", "description": "超时秒数，默认 120，上限 1200"},
            },
            "required": ["path"],
        },
        handler=lean_check,
    ),
    Tool(
        name="lean_diagnostics",
        description="通过 Lean 语言服务器取单个文件的实时诊断（错误 / 警告 / 信息，带行列号与消息），不落盘编译产物。",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Lean 文件路径"},
                "timeout": {"type": "integer", "description": "等待文件处理的最长秒数，默认 120"},
            },
            "required": ["path"],
        },
        handler=lean_diagnostics,
    ),
    Tool(
        name="lean_goal",
        description=(
            "通过 Lean 语言服务器取指定位置的证明目标（goal state）。位置为 1 起始的行、列；"
            "通常在 tactic 行末端或 `by` 之后取，返回形如 `case … ⊢ …` 的目标文本。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Lean 文件路径"},
                "line": {"type": "integer", "description": "行号（从 1 开始）"},
                "column": {"type": "integer", "description": "列号（从 1 开始），默认 1；取行尾目标时填该行长度 + 1"},
                "timeout": {"type": "integer", "description": "最长等待秒数，默认 120"},
            },
            "required": ["path", "line"],
        },
        handler=lean_goal,
    ),
    Tool(
        name="lean_step",
        description=(
            "试跑一步 tactic，不修改原文件。mode=insert（默认）把 tactic 作为新行插入到指定行之后（缩进跟随该行；行尾为 `by` 时多缩进 2 格）；"
            "mode=replace 用 tactic 替换指定行（用于替换 sorry / skip / 已有失败 tactic）。经语言服务器返回执行后的剩余目标与新增诊断。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Lean 文件路径"},
                "line": {"type": "integer", "description": "锚点行号（从 1 开始）：insert 为在其后插入，replace 为替换该行"},
                "tactic": {"type": "string", "description": "要试跑的单行 tactic"},
                "mode": {"type": "string", "enum": ["insert", "replace"], "description": "insert=插入到该行之后（默认）；replace=替换该行"},
                "timeout": {"type": "integer", "description": "最长等待秒数，默认 120"},
            },
            "required": ["path", "line", "tactic"],
        },
        handler=lean_step,
    ),
]
