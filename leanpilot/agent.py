"""智能体主循环：调用模型 -> 执行工具 -> 回灌结果 -> 直至最终答复。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Callable

from .tools import Tool, ToolContext, execute

# 同一工具 + 相同参数连续重复达到该次数后，不再执行，直接回拦截消息（省 token、防死循环）
LOOP_GUARD_LIMIT = 3

EventHandler = Callable[[str, dict], None]


@dataclass
class Agent:
    client: object
    tools: list[Tool]
    system_prompt: str
    ctx: ToolContext
    max_steps: int = 30
    max_history_chars: int = 400_000
    messages: list[dict] = field(default_factory=list)
    usage: dict = field(default_factory=lambda: {"input": 0, "output": 0})  # 累计 token 用量
    on_event: EventHandler | None = None

    def _emit(self, kind: str, **data) -> None:
        if self.on_event is not None:
            self.on_event(kind, data)

    def clear(self) -> None:
        self.messages.clear()

    def run(self, user_input: str) -> str:
        """执行一轮任务，返回最终答复文本。模型接口异常向上抛出（LLMError）。"""
        self.messages.append({"role": "user", "content": user_input})
        schemas = [t.schema() for t in self.tools]
        last_key: str | None = None
        streak = 0

        for _ in range(max(1, self.max_steps)):
            self._emit("thinking")
            resp = self.client.chat(self.system_prompt, self.messages, schemas)
            u = resp.get("usage") or {}
            self.usage["input"] += int(u.get("input") or 0)
            self.usage["output"] += int(u.get("output") or 0)
            content = resp.get("content") or ""
            calls = resp.get("tool_calls") or []

            if content.strip():
                self._emit("assistant", text=content)
            if not calls:
                self.messages.append({"role": "assistant", "content": content})
                return content

            self.messages.append({"role": "assistant", "content": content, "tool_calls": calls})
            for call in calls:
                name = call.get("name") or ""
                args = call.get("arguments") or {}
                self._emit("tool_call", name=name, args=args)
                key = name + "\n" + json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
                if key == last_key:
                    streak += 1
                else:
                    last_key, streak = key, 1
                if streak >= LOOP_GUARD_LIMIT:
                    result = (
                        f"错误：重复调用拦截——相同工具与参数的调用已连续出现 {streak} 次，本次未执行。"
                        "不要原样重试：先读上一次结果，换参数或换思路，必要时用 lean_search / web_search 查证。"
                    )
                elif "_raw" in args and len(args) == 1:
                    result = f"错误：工具 {name} 的参数不是合法 JSON：{str(args['_raw'])[:200]}"
                else:
                    result = execute(self.tools, name, args, self.ctx)
                    if streak == LOOP_GUARD_LIMIT - 1:
                        result += f"\n（提示：与上一次调用完全相同，已连续重复 {streak} 次；勿原样重试。）"
                self._emit("tool_result", name=name, args=args, result=result)
                self.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id") or name,
                        "name": name,
                        "content": result or "（无输出）",
                    }
                )
            self._compact_if_needed()

        msg = f"已达到最大步数上限（{self.max_steps}），任务未收尾。可加大 --max-steps 后让我继续。"
        self.messages.append({"role": "assistant", "content": msg})
        self._emit("assistant", text=msg)
        return msg

    # ------------------------------------------------------------ 上下文防溢

    def history_chars(self) -> int:
        total = 0
        for m in self.messages:
            total += len(m.get("content") or "")
            for tc in m.get("tool_calls") or []:
                total += len(json.dumps(tc.get("arguments") or {}, ensure_ascii=False))
        return total

    def _compact_if_needed(self) -> None:
        """历史过长时，从最早的过长工具输出开始压缩，保留首尾，避免撑爆上下文。"""
        if self.history_chars() <= self.max_history_chars:
            return
        changed = False
        for m in self.messages:
            if self.history_chars() <= self.max_history_chars:
                break
            if m.get("role") == "tool" and len(m.get("content") or "") > 800:
                body = m["content"]
                m["content"] = body[:400] + "\n...[早期工具输出已压缩]...\n" + body[-200:]
                changed = True
        if changed:
            self._emit("compacted")
