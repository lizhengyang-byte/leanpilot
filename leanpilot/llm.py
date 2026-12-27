"""LLM 客户端：OpenAI 兼容 Chat Completions 与 Anthropic Messages。仅用标准库。

内部规范消息格式（agent.messages）：
  {"role": "user", "content": str}
  {"role": "assistant", "content": str, "tool_calls": [{"id", "name", "arguments": dict}]}
  {"role": "tool", "tool_call_id": str, "name": str, "content": str}
"""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request

DEFAULT_TIMEOUT = 300

# 瞬态错误重试：429 限流与 5xx 服务端错误最多尝试 RETRY_MAX_ATTEMPTS 次
RETRY_STATUS = frozenset({429, 500, 502, 503, 504, 529})
RETRY_MAX_ATTEMPTS = 3
RETRY_MAX_WAIT = 10.0  # 单次退避上限（秒），Retry-After 超出也截断到此值

_sleep = time.sleep  # 测试可替换，避免真等


class LLMError(RuntimeError):
    pass


def _retry_wait(headers, attempt: int) -> float:
    """优先取 Retry-After（截断上限），否则指数退避 1s、2s…"""
    try:
        val = headers.get("Retry-After") if headers is not None else None
        if val is not None and str(val).strip() != "":
            return max(0.0, min(float(val), RETRY_MAX_WAIT))
    except (TypeError, ValueError):
        pass
    return float(min(2 ** (attempt - 1), RETRY_MAX_WAIT))


def _post_json(url: str, payload: dict, headers: dict, timeout: int = DEFAULT_TIMEOUT) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    for attempt in range(1, RETRY_MAX_ATTEMPTS + 1):
        req = urllib.request.Request(
            url, data=data, method="POST", headers={"Content-Type": "application/json", **headers}
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            break
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:600]
            if exc.code in RETRY_STATUS and attempt < RETRY_MAX_ATTEMPTS:
                _sleep(_retry_wait(exc.headers, attempt))
                continue
            raise LLMError(f"接口返回 HTTP {exc.code}：{body}") from None
        except urllib.error.URLError as exc:
            raise LLMError(f"无法连接模型接口：{exc.reason}") from None
        except (socket.timeout, TimeoutError):
            raise LLMError(f"模型接口超过 {timeout}s 未响应") from None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise LLMError(f"接口响应不是合法 JSON：{raw[:300]}") from None


def _parse_arguments(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    text = raw if isinstance(raw, str) else ""
    if not text.strip():
        return {}
    try:
        val = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {"_raw": text}
    return val if isinstance(val, dict) else {"_raw": text}


# ---------------------------------------------------------------- 消息转换


def to_openai_messages(messages: list[dict], system: str) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        role = m["role"]
        if role == "user":
            out.append({"role": "user", "content": m.get("content") or ""})
        elif role == "assistant":
            calls = m.get("tool_calls") or []
            item: dict = {"role": "assistant", "content": m.get("content") or (None if calls else "")}
            if calls:
                item["tool_calls"] = [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": json.dumps(tc.get("arguments") or {}, ensure_ascii=False),
                        },
                    }
                    for tc in calls
                ]
            out.append(item)
        elif role == "tool":
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": m.get("tool_call_id") or "",
                    "content": m.get("content") or "（无输出）",
                }
            )
    return out


def _merge_append(out: list[dict], role: str, blocks: list[dict]) -> None:
    if out and out[-1]["role"] == role:
        out[-1]["content"].extend(blocks)
    else:
        out.append({"role": role, "content": list(blocks)})


def to_anthropic_messages(messages: list[dict]) -> list[dict]:
    """Anthropic 要求 user / assistant 交替出现，tool_result 作为 user 内容块。"""
    out: list[dict] = []
    for m in messages:
        role = m["role"]
        if role == "user":
            _merge_append(out, "user", [{"type": "text", "text": m.get("content") or " "}])
        elif role == "assistant":
            blocks: list[dict] = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for tc in m.get("tool_calls") or []:
                args = tc.get("arguments") or {}
                if "_raw" in args:
                    args = {}
                blocks.append({"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": args})
            if not blocks:
                blocks = [{"type": "text", "text": " "}]
            _merge_append(out, "assistant", blocks)
        elif role == "tool":
            _merge_append(
                out,
                "user",
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": m.get("tool_call_id") or "",
                        "content": m.get("content") or "（无输出）",
                    }
                ],
            )
    return out


# ---------------------------------------------------------------- 客户端


class BaseClient:
    def chat(self, system: str, messages: list[dict], tools: list[dict]) -> dict:
        raise NotImplementedError


class OpenAIClient(BaseClient):
    """OpenAI 兼容的 /chat/completions（DeepSeek、通义、Kimi、GLM、本地 vLLM 等均适用）。"""

    def __init__(self, base_url: str, api_key: str, model: str, max_tokens: int | None = None,
                 timeout: int = DEFAULT_TIMEOUT):
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key
        self.model = model
        self.max_tokens = max_tokens
        self.timeout = timeout

    def chat(self, system: str, messages: list[dict], tools: list[dict]) -> dict:
        body: dict = {"model": self.model, "messages": to_openai_messages(messages, system)}
        if self.max_tokens:
            body["max_tokens"] = self.max_tokens
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["parameters"],
                    },
                }
                for t in tools
            ]
            body["tool_choice"] = "auto"
        data = _post_json(
            f"{self.base_url}/chat/completions",
            body,
            {"Authorization": f"Bearer {self.api_key}"},
            self.timeout,
        )
        choices = data.get("choices") or []
        if not choices:
            raise LLMError(f"模型响应缺少 choices：{str(data)[:300]}")
        msg = choices[0].get("message") or {}
        content = msg.get("content") or ""
        if isinstance(content, list):  # 个别兼容实现返回分段内容
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        calls = []
        for i, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            calls.append(
                {
                    "id": tc.get("id") or f"call_{i}",
                    "name": fn.get("name") or "",
                    "arguments": _parse_arguments(fn.get("arguments")),
                }
            )
        usage = data.get("usage") or {}
        return {
            "content": content,
            "tool_calls": calls,
            "usage": {
                "input": int(usage.get("prompt_tokens") or 0),
                "output": int(usage.get("completion_tokens") or 0),
            },
        }


class AnthropicClient(BaseClient):
    """Anthropic Messages API（/v1/messages）。"""

    def __init__(self, base_url: str, api_key: str, model: str, max_tokens: int | None = None,
                 timeout: int = DEFAULT_TIMEOUT):
        self.base_url = (base_url or "https://api.anthropic.com").rstrip("/")
        self.api_key = api_key
        self.model = model
        self.max_tokens = max_tokens or 8192
        self.timeout = timeout

    def chat(self, system: str, messages: list[dict], tools: list[dict]) -> dict:
        body: dict = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": to_anthropic_messages(messages),
        }
        if tools:
            body["tools"] = [
                {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                for t in tools
            ]
        data = _post_json(
            f"{self.base_url}/v1/messages",
            body,
            {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
            self.timeout,
        )
        parts: list[str] = []
        calls: list[dict] = []
        for i, block in enumerate(data.get("content") or []):
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                parts.append(block.get("text") or "")
            elif block.get("type") == "tool_use":
                args = block.get("input")
                calls.append(
                    {
                        "id": block.get("id") or f"toolu_{i}",
                        "name": block.get("name") or "",
                        "arguments": args if isinstance(args, dict) else {},
                    }
                )
        usage = data.get("usage") or {}
        return {
            "content": "".join(parts),
            "tool_calls": calls,
            "usage": {
                "input": int(usage.get("input_tokens") or 0),
                "output": int(usage.get("output_tokens") or 0),
            },
        }


def build_client(cfg) -> BaseClient:
    if cfg.provider == "anthropic":
        return AnthropicClient(cfg.base_url, cfg.api_key, cfg.model, cfg.max_tokens, cfg.timeout)
    return OpenAIClient(cfg.base_url, cfg.api_key, cfg.model, cfg.max_tokens, cfg.timeout)
