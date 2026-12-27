"""工具注册表：统一管理工具定义、参数模式与执行。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

# 单次工具结果进入上下文的硬上限（字符）
MAX_TOOL_RESULT_CHARS = 80_000


@dataclass
class ToolContext:
    """一次会话内各工具共享的上下文。"""

    cwd: Path
    # 确认回调：(工具名, 摘要) -> 是否放行；为 None 表示不询问、直接放行
    confirm: Callable[[str, str], bool] | None = None


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    handler: Callable[..., str]

    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


def _truncate(text: str, limit: int = MAX_TOOL_RESULT_CHARS) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit // 2]
    tail = text[-(limit // 2) :]
    return f"{head}\n...<结果过长，已省略 {len(text) - limit} 字符>...\n{tail}"


# 需要事先征询确认的工具：写入类与执行类
MUTATING_TOOLS = ("write", "edit", "bash", "lean_build", "lean_check")


def default_tools() -> list[Tool]:
    """全部内置工具：read / write / edit / bash / web_search / web_fetch + Lean 6 件套 + 论文 2 件套 + 蓝图 + 验证门。"""
    from .bash import BASH_TOOLS
    from .fs import FS_TOOLS
    from .lean import LEAN_TOOLS
    from .lean_search import LEAN_SEARCH_TOOLS
    from .blueprint import BLUEPRINT_TOOLS
    from .papers import PAPER_TOOLS
    from .verify import VERIFY_TOOLS
    from .web import WEB_TOOLS

    return [
        *FS_TOOLS, *BASH_TOOLS, *WEB_TOOLS, *LEAN_TOOLS, *LEAN_SEARCH_TOOLS, *PAPER_TOOLS,
        *BLUEPRINT_TOOLS, *VERIFY_TOOLS,
    ]


def execute(tools: list[Tool], name: str, args: dict, ctx: ToolContext) -> str:
    """按名称执行工具，任何异常都转为文本结果返回给模型，不中断主循环。"""
    tool = next((t for t in tools if t.name == name), None)
    if tool is None:
        return f"错误：未知工具 {name!r}。可用工具：{', '.join(t.name for t in tools)}"

    if not isinstance(args, dict):
        return f"错误：工具 {name} 的参数必须是 JSON 对象。"

    declared = tool.parameters.get("properties", {})
    unknown = [k for k in args if k not in declared]
    kwargs = {k: v for k, v in args.items() if k in declared}

    # 必填项校验
    missing = [k for k in tool.parameters.get("required", []) if kwargs.get(k) in (None, "")]
    if missing:
        return f"错误：工具 {name} 缺少必填参数：{', '.join(missing)}"

    # 变更类工具先征询确认
    if tool.name in MUTATING_TOOLS and ctx.confirm is not None:
        from ..ui import summarize_tool

        if not ctx.confirm(tool.name, summarize_tool(tool.name, kwargs)):
            return "用户拒绝了本次操作。"

    try:
        result = tool.handler(ctx, **kwargs)
    except Exception as exc:  # noqa: BLE001 - 工具错误须回传给模型
        result = f"错误：{type(exc).__name__}: {exc}"
    if not isinstance(result, str):
        result = json.dumps(result, ensure_ascii=False, indent=2)
    if unknown:
        result += f"\n（提示：已忽略未定义参数 {', '.join(unknown)}）"
    return _truncate(result)
