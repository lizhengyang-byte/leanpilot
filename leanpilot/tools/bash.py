"""终端工具：bash（POSIX 用 bash，Windows 用 PowerShell）。"""

from __future__ import annotations

import os
import subprocess
import time

from . import Tool, ToolContext

MAX_OUTPUT_CHARS = 24_000
DEFAULT_TIMEOUT = 120
MAX_TIMEOUT = 600


def _decode(data: bytes) -> str:
    for enc in ("utf-8", "gbk" if os.name == "nt" else "utf-8"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _clip(text: str) -> str:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    head, tail = text[:8000], text[-12000:]
    return f"{head}\n...<输出过长，已省略中间 {len(text) - len(head) - len(tail)} 字符>...\n{tail}"


def _shell_argv(command: str) -> list[str]:
    if os.name == "nt":
        return ["powershell", "-NoLogo", "-NoProfile", "-Command", command]
    return ["bash", "-c", command]


def shell_name() -> str:
    return "PowerShell" if os.name == "nt" else "bash"


def bash(ctx: ToolContext, command: str, timeout: int = DEFAULT_TIMEOUT) -> str:
    cmd = str(command)
    if not cmd.strip():
        return "错误：command 不能为空。"
    try:
        timeout = max(1, min(int(timeout or DEFAULT_TIMEOUT), MAX_TIMEOUT))
    except (TypeError, ValueError):
        timeout = DEFAULT_TIMEOUT

    env = dict(os.environ)
    env.setdefault("PAGER", "cat")
    env.setdefault("GIT_PAGER", "cat")

    start = time.monotonic()
    try:
        proc = subprocess.run(
            _shell_argv(cmd),
            cwd=str(ctx.cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            env=env,
        )
        out = _decode(proc.stdout or b"").strip()
        elapsed = time.monotonic() - start
        body = _clip(out) if out else "（无输出）"
        return f"exit_code: {proc.returncode}  (耗时 {elapsed:.1f}s)\n{body}"
    except subprocess.TimeoutExpired as exc:
        partial = _decode(exc.output or b"").strip()
        tail = f"\n部分输出：\n{_clip(partial)}" if partial else ""
        return f"错误：命令超过 {timeout}s 未结束，已终止。{tail}"
    except FileNotFoundError as exc:
        return f"错误：找不到终端解释器：{exc}"


BASH_TOOLS: list[Tool] = [
    Tool(
        name="bash",
        description=(
            "在当前工作目录执行终端命令并返回合并后的输出与退出码。"
            "Linux/macOS 用 bash -c，Windows 用 PowerShell -Command。"
            "适合运行 lake build、lean、git、目录查看等。每次调用是独立进程，不保留 cd 状态。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "要执行的命令"},
                "timeout": {
                    "type": "integer",
                    "description": f"超时秒数，默认 {DEFAULT_TIMEOUT}，上限 {MAX_TIMEOUT}",
                },
            },
            "required": ["command"],
        },
        handler=bash,
    ),
]