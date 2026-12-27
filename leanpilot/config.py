"""配置加载：命令行参数 > 环境变量 > ~/.leanpilot/config.json > 环境变量自动探测。

环境变量：
  LEANPILOT_PROVIDER   openai（OpenAI 兼容，默认）| anthropic
  LEANPILOT_API_KEY    API 密钥（配合 LEANPILOT_BASE_URL / LEANPILOT_MODEL 可接任意兼容服务）
  LEANPILOT_BASE_URL   接口基础地址，如 https://api.deepseek.com/v1
  LEANPILOT_MODEL      模型名
  ANTHROPIC_API_KEY / DEEPSEEK_API_KEY / OPENAI_API_KEY  按厂商自动探测
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

CONFIG_PATH = Path(os.path.expanduser("~/.leanpilot/config.json"))

# name -> (kind, 默认 base_url, 默认模型, 对应密钥环境变量)
PRESETS: dict[str, tuple[str, str, str, str]] = {
    "anthropic": ("anthropic", "https://api.anthropic.com", "claude-sonnet-4-5", "ANTHROPIC_API_KEY"),
    "deepseek": ("openai", "https://api.deepseek.com/v1", "deepseek-chat", "DEEPSEEK_API_KEY"),
    "openai": ("openai", "https://api.openai.com/v1", "gpt-4o-mini", "OPENAI_API_KEY"),
}


class ConfigError(RuntimeError):
    pass


@dataclass
class Config:
    provider: str  # 接口类型："openai" 或 "anthropic"
    model: str
    api_key: str
    base_url: str = ""
    max_tokens: int | None = None
    timeout: int = 300
    max_steps: int = 30


def mask_key(key: str) -> str:
    if len(key) <= 10:
        return "***"
    return f"{key[:3]}***{key[-4:]}"


def _read_file() -> dict:
    if not CONFIG_PATH.exists():
        return {}
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ConfigError(f"配置文件解析失败：{CONFIG_PATH}（{exc}）") from None
    if not isinstance(data, dict):
        raise ConfigError(f"配置文件必须是 JSON 对象：{CONFIG_PATH}")
    return data


def load_config(
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    provider: str | None = None,
    max_steps: int | None = None,
    max_tokens: int | None = None,
) -> Config:
    fc = _read_file()
    env = os.environ

    name = provider or env.get("LEANPILOT_PROVIDER") or fc.get("provider")
    key = api_key or env.get("LEANPILOT_API_KEY") or fc.get("api_key") or ""

    if not name:
        if key:
            name = "openai"
        elif env.get("ANTHROPIC_API_KEY"):
            name = "anthropic"
        elif env.get("DEEPSEEK_API_KEY"):
            name = "deepseek"
        elif env.get("OPENAI_API_KEY"):
            name = "openai"
        else:
            name = "openai"

    kind, default_base, default_model, env_key = PRESETS.get(name, ("openai", "", "", ""))
    if not key and env_key:
        key = env.get(env_key, "")

    if not key:
        raise ConfigError(
            "未找到 API 密钥。任选其一：\n"
            "  1) 设置 LEANPILOT_API_KEY（可配 LEANPILOT_BASE_URL / LEANPILOT_MODEL 接任意 OpenAI 兼容服务）；\n"
            "  2) 设置厂商环境变量：ANTHROPIC_API_KEY / DEEPSEEK_API_KEY / OPENAI_API_KEY；\n"
            f"  3) 在 {CONFIG_PATH} 中写入 {{\"api_key\": \"...\", \"model\": \"...\", \"base_url\": \"...\"}}。"
        )

    mdl = model or env.get("LEANPILOT_MODEL") or fc.get("model") or default_model
    if not mdl:
        raise ConfigError("未指定模型。请用 --model、LEANPILOT_MODEL 或配置文件 model 字段指定。")
    base = base_url or env.get("LEANPILOT_BASE_URL") or fc.get("base_url") or default_base

    return Config(
        provider=kind,
        model=mdl,
        api_key=key,
        base_url=base,
        max_tokens=max_tokens if max_tokens is not None else fc.get("max_tokens"),
        timeout=int(fc.get("timeout") or 300),
        max_steps=int(max_steps or fc.get("max_steps") or 30),
    )