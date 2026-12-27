"""文件工具：read / write / edit。"""

from __future__ import annotations

import os
from pathlib import Path

from . import Tool, ToolContext

MAX_READ_LINES = 1000
MAX_READ_CHARS = 60_000


def _resolve(ctx: ToolContext, path: str) -> Path:
    raw = str(path).strip()
    if raw.startswith("@"):  # 部分模型习惯给路径加 @ 前缀
        raw = raw[1:]
    p = Path(os.path.expanduser(raw))
    if not p.is_absolute():
        p = ctx.cwd / p
    return p.resolve()


def read(ctx: ToolContext, path: str, offset: int = 1, limit: int = 200) -> str:
    p = _resolve(ctx, path)
    if not p.exists():
        return f"错误：文件不存在：{p}"
    if p.is_dir():
        entries = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))
        lines = [f"目录：{p}", f"共 {len(entries)} 项："]
        for e in entries[:200]:
            lines.append(f"  {'[D]' if e.is_dir() else '[F]'} {e.name}")
        if len(entries) > 200:
            lines.append(f"  ...（另有 {len(entries) - 200} 项）")
        return "\n".join(lines)

    data = p.read_bytes()
    if b"\x00" in data[:2048]:
        return f"错误：{p} 是二进制文件，不支持按文本读取。"
    text = data.decode("utf-8", errors="replace")

    offset = max(1, int(offset or 1))
    limit = max(1, min(int(limit or 200), MAX_READ_LINES))
    all_lines = text.splitlines()
    total = len(all_lines)
    chunk = all_lines[offset - 1 : offset - 1 + limit]

    out_lines: list[str] = []
    used = 0
    cut = False
    for idx, line in enumerate(chunk, start=offset):
        row = f"{idx:>6}\t{line}"
        if used + len(row) + 1 > MAX_READ_CHARS:
            cut = True
            break
        out_lines.append(row)
        used += len(row) + 1
    end = offset + len(out_lines) - 1
    footer = f"\n（第 {offset}-{end} 行，共 {total} 行）"
    if end < total:
        footer += f"；余下内容请用 offset={end + 1} 继续读取。"
    if cut:
        footer += "（单次字符上限已到，已提前截断）"
    return "\n".join(out_lines) + footer


def write(ctx: ToolContext, path: str, content: str) -> str:
    p = _resolve(ctx, path)
    if p.is_dir():
        return f"错误：{p} 是目录，不能写入文件。"
    p.parent.mkdir(parents=True, exist_ok=True)
    existed = p.exists()
    p.write_text(str(content), encoding="utf-8")
    return f"已{'覆盖' if existed else '新建'}文件 {p}（{len(str(content))} 字符）。"


def edit(ctx: ToolContext, path: str, old_string: str, new_string: str, replace_all: bool = False) -> str:
    p = _resolve(ctx, path)
    if not p.exists():
        return f"错误：文件不存在：{p}（新文件请用 write）"
    if p.is_dir():
        return f"错误：{p} 是目录。"
    if old_string == "":
        return "错误：old_string 不能为空。"
    if old_string == new_string:
        return "错误：old_string 与 new_string 完全相同，无需编辑。"
    text = p.read_text(encoding="utf-8", errors="replace")
    count = text.count(old_string)
    if count == 0:
        return (
            f"错误：在 {p} 中未找到 old_string。"
            "请先用 read 查看文件，确保待替换文本逐字一致（含空白与缩进）。"
        )
    if count > 1 and not replace_all:
        return (
            f"错误：old_string 在 {p} 中出现 {count} 次，不唯一。"
            "请扩大上下文使其唯一，或设置 replace_all=true。"
        )
    new_text = text.replace(old_string, new_string) if replace_all else text.replace(old_string, new_string, 1)
    p.write_text(new_text, encoding="utf-8")
    return f"已编辑 {p}：替换 {count if replace_all else 1} 处。"


FS_TOOLS: list[Tool] = [
    Tool(
        name="read",
        description=(
            "读取文本文件，返回带行号的内容。可用 offset/limit 分页；path 为目录时列出目录项。"
            "修改文件前必须先 read。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "文件路径（相对当前工作目录或绝对路径）"},
                "offset": {"type": "integer", "description": "起始行号（从 1 开始），默认 1"},
                "limit": {"type": "integer", "description": "最多读取的行数，默认 200，上限 1000"},
            },
            "required": ["path"],
        },
        handler=read,
    ),
    Tool(
        name="write",
        description="新建文件或整文件覆盖写入（自动创建父目录）。仅用于新建或整体重写，局部修改请用 write。",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "文件路径"},
                "content": {"type": "string", "description": "完整文件内容"},
            },
            "required": ["path", "content"],
        },
        handler=write,
    ),
    Tool(
        name="edit",
        description=(
            "对文件做精确字符串替换。old_string 必须与文件内容逐字一致（含空白）；"
            "默认要求唯一匹配，replace_all=true 时替换全部匹配。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "文件路径"},
                "old_string": {"type": "string", "description": "要被替换的原文"},
                "new_string": {"type": "string", "description": "替换后的新文本"},
                "replace_all": {"type": "boolean", "description": "是否替换所有匹配，默认 false"},
            },
            "required": ["path", "old_string", "new_string"],
        },
        handler=edit,
    ),
]